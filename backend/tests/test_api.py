from __future__ import annotations

import io
import json
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
import pytest
import pytest_asyncio
from PIL import Image

from app.ai import FoodRecognizerChain, ProviderError
from app.ai.base import FoodProvider
from app.config import Settings
from app.db import Base
from app.main import create_app
from app.telegram_auth import sign_init_data

BOT_TOKEN = "123456:TEST_TOKEN"

OSH_JSON = json.dumps({
    "is_food": True,
    "items": [{"name": "Osh", "name_en": "Plov", "confidence": 0.9, "kcal_100g": 200,
               "protein_100g": 6, "fat_100g": 10, "carbs_100g": 22, "estimated_grams": 350}],
})


class FakeProvider(FoodProvider):
    def __init__(self, name="fake", fail=False):
        super().__init__("k", "fake-model", client=None)  # type: ignore[arg-type]
        self.name, self.fail, self.calls = name, fail, 0

    async def _call(self, image, mime_type):
        self.calls += 1
        if self.fail:
            raise ProviderError(self.name, "503")
        assert mime_type == "image/jpeg"
        return OSH_JSON


def init_data(user_id=111, first_name="Ali", auth_date=None, token=BOT_TOKEN) -> str:
    fields = {
        "auth_date": str(auth_date or int(time.time())),
        "query_id": "AAE",
        "user": json.dumps({"id": user_id, "first_name": first_name, "language_code": "uz"}),
    }
    fields["hash"] = sign_init_data(fields, token)
    return urlencode(fields)


def auth(user_id=111, **kw):
    return {"Authorization": "tma " + init_data(user_id, **kw)}


def jpeg_bytes(size=(1600, 1200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 120, 40)).save(buf, "JPEG")
    return buf.getvalue()


@pytest_asyncio.fixture
async def make_client(tmp_path):
    clients = []

    async def _make(providers=None, **settings_kw):
        settings = Settings(**{
            "_env_file": None,
            "bot_token": BOT_TOKEN,
            "database_url": f"sqlite+aiosqlite:///{tmp_path}/test_{len(clients)}.db",
            "app_env": "prod",
            "media_dir": str(tmp_path / "media"),
            "background_jobs": False,
            "dish_images": False,
            **settings_kw,
        })
        chain = FoodRecognizerChain(providers if providers is not None else [FakeProvider()])
        app = create_app(settings, chain)
        ctx = app.router.lifespan_context(app)
        await ctx.__aenter__()
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        clients.append((client, ctx))
        return client

    yield _make
    for client, ctx in clients:
        await client.aclose()
        await ctx.__aexit__(None, None, None)


@pytest_asyncio.fixture
async def client(make_client):
    return await make_client()


# ---------- Autentifikatsiya ----------

@pytest.mark.asyncio
async def test_health(client):
    assert (await client.get("/api/health")).json() == {"ok": True}


@pytest.mark.asyncio
async def test_no_auth_rejected(client):
    assert (await client.get("/api/me")).status_code == 401


@pytest.mark.asyncio
async def test_wrong_signature_rejected(client):
    r = await client.get("/api/me", headers={"Authorization": "tma " + init_data(token="999:OTHER")})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_expired_init_data_rejected(client):
    old = int(time.time()) - 3 * 86400
    assert (await client.get("/api/me", headers=auth(auth_date=old))).status_code == 401


@pytest.mark.asyncio
async def test_dev_bypass_only_in_dev(make_client):
    prod = await make_client(dev_user_id=5)
    assert (await prod.get("/api/me")).status_code == 401
    dev = await make_client(dev_user_id=5, app_env="dev")
    assert (await dev.get("/api/me")).json()["id"] == 5


@pytest.mark.asyncio
async def test_me_created_and_updated(client):
    r = await client.get("/api/me", headers=auth())
    assert r.status_code == 200
    me = r.json()
    assert me["id"] == 111 and me["first_name"] == "Ali" and me["daily_kcal_goal"] == 2000
    assert me["timezone"] == "Asia/Tashkent"

    r = await client.patch("/api/me", headers=auth(), json={"daily_kcal_goal": 2500, "timezone": "Europe/Moscow"})
    assert r.json()["daily_kcal_goal"] == 2500 and r.json()["timezone"] == "Europe/Moscow"
    bad = await client.patch("/api/me", headers=auth(), json={"timezone": "Mars/Base"})
    assert bad.status_code == 422


# ---------- AI tanish ----------

@pytest.mark.asyncio
async def test_recognize_success(client):
    r = await client.post("/api/recognize", headers=auth(), files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["is_food"] and body["provider"] == "fake"
    item = body["items"][0]
    assert item["suggested_grams"] == 350 and item["suggested"]["kcal"] == 700
    assert body["remaining_today"] == 49

    # Avtomatik bugungi ro'yxatga saqlangan
    assert len(body["saved_meals"]) == 1
    saved = body["saved_meals"][0]
    assert saved["name"] == "Osh" and saved["grams"] == 350 and saved["kcal"] == 700
    assert saved["ai_provider"] == "fake"
    assert body["today_totals"]["kcal"] == 700 and body["goal_kcal"] == 2000
    day = (await client.get("/api/stats/day", headers=auth())).json()
    assert day["totals"]["kcal"] == 700 and len(day["meals"]) == 1

    # Ikkinchi rasm — jami yig'iladi
    r = await client.post("/api/recognize", headers=auth(), files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.json()["today_totals"]["kcal"] == 1400

    # Noto'g'ri gramm bo'lsa tuzatish mumkin
    r = await client.patch(f"/api/meals/{saved['id']}", headers=auth(), json={"grams": 200})
    assert r.json()["kcal"] == 400


@pytest.mark.asyncio
async def test_recognize_without_auto_save(client):
    r = await client.post("/api/recognize?auto_save=false", headers=auth(),
                          files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.json()["saved_meals"] == [] and r.json()["today_totals"]["kcal"] == 0


@pytest.mark.asyncio
async def test_not_food_is_not_saved(make_client):
    class NotFood(FakeProvider):
        async def _call(self, image, mime_type):
            return json.dumps({"is_food": False, "items": []})

    c = await make_client([NotFood()])
    r = await c.post("/api/recognize", headers=auth(), files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    body = r.json()
    assert body["is_food"] is False and body["saved_meals"] == []
    assert (await c.get("/api/meals", headers=auth())).json() == []


@pytest.mark.asyncio
async def test_recognize_png_converted_to_jpeg(client):
    buf = io.BytesIO()
    Image.new("RGBA", (300, 300)).save(buf, "PNG")
    r = await client.post("/api/recognize", headers=auth(), files={"photo": ("a.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_recognize_rejects_non_image(client):
    r = await client.post("/api/recognize", headers=auth(), files={"photo": ("a.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_recognize_fallback_and_all_failed(make_client):
    bad, good = FakeProvider("bad", fail=True), FakeProvider("good")
    c = await make_client([bad, good])
    r = await c.post("/api/recognize", headers=auth(), files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.json()["provider"] == "good"

    c2 = await make_client([FakeProvider("x", fail=True)])
    r = await c2.post("/api/recognize", headers=auth(), files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 503


@pytest.mark.asyncio
async def test_daily_limit(make_client):
    c = await make_client(daily_ai_limit=2)
    files = lambda: {"photo": ("a.jpg", jpeg_bytes((100, 100)), "image/jpeg")}  # noqa: E731
    for _ in range(2):
        assert (await c.post("/api/recognize", headers=auth(), files=files())).status_code == 200
    assert (await c.post("/api/recognize", headers=auth(), files=files())).status_code == 429
    # Boshqa foydalanuvchiga ta'sir qilmaydi
    assert (await c.post("/api/recognize", headers=auth(222), files=files())).status_code == 200


# ---------- Ovqatlar va statistika ----------

MEAL = {"name": "Osh", "grams": 300, "kcal_100g": 200, "protein_100g": 6, "fat_100g": 10, "carbs_100g": 22}


@pytest.mark.asyncio
async def test_meal_crud_and_day_stats(client):
    r = await client.post("/api/meals", headers=auth(), json=MEAL)
    assert r.status_code == 201
    meal = r.json()
    assert meal["kcal"] == 600 and meal["protein"] == 18

    await client.post("/api/meals", headers=auth(), json={**MEAL, "name": "Non", "grams": 100, "kcal_100g": 265})

    r = await client.patch(f"/api/meals/{meal['id']}", headers=auth(), json={"grams": 150})
    assert r.json()["kcal"] == 300

    day = (await client.get("/api/stats/day", headers=auth())).json()
    assert day["totals"]["kcal"] == 565 and len(day["meals"]) == 2 and day["goal_kcal"] == 2000

    assert (await client.delete(f"/api/meals/{meal['id']}", headers=auth())).status_code == 204
    day = (await client.get("/api/stats/day", headers=auth())).json()
    assert day["totals"]["kcal"] == 265


@pytest.mark.asyncio
async def test_users_cannot_touch_each_others_meals(client):
    meal = (await client.post("/api/meals", headers=auth(111), json=MEAL)).json()
    assert (await client.patch(f"/api/meals/{meal['id']}", headers=auth(222), json={"grams": 1})).status_code == 404
    assert (await client.delete(f"/api/meals/{meal['id']}", headers=auth(222))).status_code == 404
    assert (await client.get("/api/meals", headers=auth(222))).json() == []


@pytest.mark.asyncio
async def test_meal_validation(client):
    assert (await client.post("/api/meals", headers=auth(), json={**MEAL, "grams": 0})).status_code == 422
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert (await client.post("/api/meals", headers=auth(), json={**MEAL, "eaten_at": future})).status_code == 422


@pytest.mark.asyncio
async def test_day_boundary_uses_user_timezone(client):
    # Toshkent UTC+5: Toshkentda 00:30 bo'lganda UTC bo'yicha hali oldingi kun 19:30
    now = datetime.now(timezone.utc)
    tashkent_midnight_utc = datetime(now.year, now.month, now.day, tzinfo=timezone.utc) - timedelta(hours=5)
    eaten = tashkent_midnight_utc - timedelta(days=1) + timedelta(minutes=30)  # kecha Toshkentda 00:30
    await client.post("/api/meals", headers=auth(), json={**MEAL, "eaten_at": eaten.isoformat()})
    local_day = (eaten + timedelta(hours=5)).date()
    day = (await client.get(f"/api/stats/day?day={local_day}", headers=auth())).json()
    assert len(day["meals"]) == 1
    prev = (await client.get(f"/api/stats/day?day={local_day - timedelta(days=1)}", headers=auth())).json()
    assert prev["meals"] == []


@pytest.mark.asyncio
async def test_week_stats(client):
    now = datetime.now(timezone.utc)
    for days_ago, grams in [(0, 100), (0, 100), (2, 300)]:
        t = (now - timedelta(days=days_ago)).isoformat()
        await client.post("/api/meals", headers=auth(), json={**MEAL, "grams": grams, "eaten_at": t})
    week = (await client.get("/api/stats/week", headers=auth())).json()
    assert len(week["days"]) == 7
    assert sum(d["meals_count"] for d in week["days"]) == 3
    assert week["average_kcal"] == 500  # (400 + 600) / 2 kun
