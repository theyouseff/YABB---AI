"""Rasmlar: yuklangan ovqat rasmini saqlash, taom rasmlari ishchisi, ratsionni oldindan tuzish."""
from __future__ import annotations

import asyncio
import io
import json

import httpx
import pytest
from PIL import Image

from app.db import Base, make_engine, make_sessionmaker
from app.ai import ProviderError
from app.ai.base import FoodProvider
from app import services
from app.dish_images import DishImageWorker, DishRequest, query_variants
from app.media import dish_key, dish_rel
from app.models import MealPlan, User
from app.services import ensure_today_plan
from app.ai import FoodRecognizerChain
from tests.test_api import auth, client, jpeg_bytes, make_client  # noqa: F401
from tests.test_plan import PlanAI, menu_json, onboard
from tests.test_profile import PROFILE


def png(w=1200, h=800) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 140, 60)).save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_recognized_meal_photo_saved_and_served(client, tmp_path):  # noqa: F811
    r = await client.post("/api/recognize", headers=auth(), files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    meal = r.json()["saved_meals"][0]
    assert meal["photo_url"].startswith("/media/meals/") and meal["photo_url"].endswith(".jpg")
    # Fayl haqiqatan saqlangan va kichraytirilgan
    path = tmp_path / "media" / meal["photo_url"].removeprefix("/media/")
    assert path.exists() and max(Image.open(path).size) <= 640
    # /media orqali tarqatiladi
    got = await client.get(meal["photo_url"])
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
    # Bugungi ro'yxatda ham rasm manzili bor
    day = (await client.get("/api/stats/day", headers=auth())).json()
    assert day["meals"][0]["photo_url"] == meal["photo_url"]


def test_dish_key_is_stable():
    assert dish_key("Grilled chicken, buckwheat!") == dish_key("grilled  chicken buckwheat")
    assert dish_rel("x").startswith("dishes/")


def _photo_api(queries=None, openverse_titles=("Pizza slice", "Uzbek plov in kazan"), wiki_titles=("File:Plov.jpg",)):
    """Openverse, Wikimedia va rasm yuklashni taqlid qiladigan soxta internet."""
    queries = queries if queries is not None else []

    def handler(req: httpx.Request):
        host = req.url.host
        if host == "api.openverse.org":
            queries.append(req.url.params["q"])
            assert req.url.params["license_type"] == "commercial"
            return httpx.Response(200, json={"results": [
                {"url": f"https://live.staticflickr.com/{i}.jpg", "title": t, "width": 1024, "source": "flickr",
                 "creator": f"author{i}", "license": "by", "license_version": "2.0",
                 "foreign_landing_url": f"https://flickr.com/{i}"}
                for i, t in enumerate(openverse_titles)]})
        if host == "commons.wikimedia.org":
            return httpx.Response(200, json={"query": {"pages": {str(i): {
                "index": i, "title": t, "imageinfo": [{"width": 2000, "thumburl": f"https://upload.wikimedia.org/{i}.jpg",
                                                         "descriptionurl": "https://commons.wikimedia.org/x",
                                                         "extmetadata": {"Artist": {"value": "<a>Wiki Author</a>"},
                                                                         "LicenseShortName": {"value": "CC BY-SA 4.0"}}}]}
                for i, t in enumerate(wiki_titles)}}})
        return httpx.Response(200, content=png(1200, 900), headers={"content-type": "image/jpeg"})

    return handler


class PickAI(FoodProvider):
    def __init__(self, replies):
        super().__init__("k", "pick", client=None)  # type: ignore[arg-type]
        self.name, self.replies, self.prompts = "pick", list(replies), []

    async def _call(self, image, mime_type):
        raise ProviderError("pick", "-")

    async def _call_text(self, system, user, temperature, json_output=True):
        self.prompts.append(user)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]  # oxirgisi takrorlanadi


@pytest.mark.asyncio
async def test_real_photo_picked_by_ai_with_credit(tmp_path):
    ai = PickAI(['{"index": 1}'])
    async with httpx.AsyncClient(transport=httpx.MockTransport(_photo_api())) as http:
        w = DishImageWorker(tmp_path, http, chain=FoodRecognizerChain([ai]))
        assert await w.fetch(DishRequest("dishes/p.jpg", "uzbek plov", "Osh", "guruch, go'sht"))
    # AI nomzodlar ro'yxatini va taom nomini ko'rgan
    assert "Uzbek plov in kazan" in ai.prompts[0] and "Osh" in ai.prompts[0]
    assert Image.open(tmp_path / "dishes/p.jpg").size == (900, 600)
    credit = w.credit("dishes/p.jpg")
    assert credit["title"] == "Uzbek plov in kazan" and credit["license"] == "CC BY 2.0" and credit["creator"] == "author1"


@pytest.mark.asyncio
async def test_ai_rejects_all_then_searches_again(tmp_path):
    queries = []
    ai = PickAI(['{"index": -1, "query": "rice pilaf"}', '{"index": 2}'])
    async with httpx.AsyncClient(transport=httpx.MockTransport(_photo_api(queries))) as http:
        w = DishImageWorker(tmp_path, http, chain=FoodRecognizerChain([ai]))
        assert await w.fetch(DishRequest("dishes/q.jpg", "plov", "Osh"))
    # avval "homemade ..." (uy ovqati), keyin AI taklif qilgan so'z
    assert queries[0] == "homemade plov" and "homemade rice pilaf" in queries
    assert w.credit("dishes/q.jpg")["source"] == "wikimedia"
    assert w.credit("dishes/q.jpg")["creator"] == "Wiki Author"


@pytest.mark.asyncio
async def test_no_photo_when_ai_rejects_everything(tmp_path):
    ai = PickAI(['{"index": -1}'])
    async with httpx.AsyncClient(transport=httpx.MockTransport(_photo_api())) as http:
        w = DishImageWorker(tmp_path, http, chain=FoodRecognizerChain([ai]))
        assert not await w.fetch(DishRequest("dishes/r.jpg", "plov", "Osh"))
    assert not (tmp_path / "dishes/r.jpg").exists()


def test_query_variants_short_and_homemade():
    v = query_variants("scrambled eggs with spinach, tomatoes, and mushrooms on a plate")
    assert v[0] == "homemade scrambled eggs" and all(len(x.split()) <= 3 for x in v)
    assert query_variants("uzbek plov") == ["homemade uzbek plov", "uzbek plov", "plov"]


@pytest.mark.asyncio
async def test_relaxed_pick_when_nothing_perfect(tmp_path):
    # AI qat'iy rejimda hammasini rad etadi, lekin oxirgi "yumshoq" tanlovda eng yaqinini beradi
    ai = PickAI(['{"index": -1, "query": "yogurt bowl"}', '{"index": -1}', '{"index": 1}'])
    async with httpx.AsyncClient(transport=httpx.MockTransport(_photo_api())) as http:
        w = DishImageWorker(tmp_path, http, chain=FoodRecognizerChain([ai]))
        assert await w.fetch(DishRequest("dishes/y.jpg", "greek yogurt", "Yogurt"))
    assert len(ai.prompts) == 3  # 2 ta qat'iy + 1 ta yumshoq tanlov
    assert (tmp_path / "dishes/y.jpg").exists()


@pytest.mark.asyncio
async def test_restaurant_and_painting_photos_filtered(tmp_path):
    api = _photo_api(openverse_titles=("Plov at Rayhon restaurant", "Homemade plov", "Cafe menu plov"),
                     wiki_titles=("File:Still life with plov - painting.jpg",))
    async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as http:
        cands = await DishImageWorker(tmp_path, http).search("plov")
    assert {c.title for c in cands} == {"Homemade plov"}


@pytest.mark.asyncio
async def test_missed_dish_not_searched_again(tmp_path):
    ai = PickAI(['{"index": -1}'])
    photos = _photo_api()

    def api(req):  # AI rasm generatori ham ishlamayapti
        return httpx.Response(503) if req.url.host == "image.pollinations.ai" else photos(req)

    async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as http:
        w = DishImageWorker(tmp_path, http, chain=FoodRecognizerChain([ai]))
        w.enqueue("dishes/m.jpg", "plov")
        assert w.is_pending("dishes/m.jpg")
        w.start()
        for _ in range(50):
            await asyncio.sleep(0.05)
            if not w.is_pending("dishes/m.jpg"):
                break
        await w.stop()
    assert not w.is_pending("dishes/m.jpg") and w._missed_recently("dishes/m.jpg")
    w.enqueue("dishes/m.jpg", "plov")  # bir necha soat ichida qayta qidirilmaydi
    assert w.queue.qsize() == 0


@pytest.mark.asyncio
async def test_enqueue_dedupes_and_skips_existing(tmp_path):
    w = DishImageWorker(tmp_path, http=None)  # type: ignore[arg-type]
    w.enqueue("dishes/a.jpg", "q")
    w.enqueue("dishes/a.jpg", "q")
    assert w.queue.qsize() == 1
    (tmp_path / "dishes").mkdir()
    (tmp_path / "dishes/c.jpg").write_bytes(b"x")
    w.enqueue("dishes/c.jpg", "q")
    assert w.queue.qsize() == 1


@pytest.mark.asyncio
async def test_plan_includes_recipe_and_image_url(make_client, tmp_path):  # noqa: F811
    c = await make_client([PlanAI()])
    await onboard(c)
    plan = (await c.get("/api/plan/today", headers=auth())).json()
    breakfast = plan["meals"][0]
    assert breakfast["steps"] == ["Tvorogni soling.", "Banan qo'shing."]
    assert breakfast["image_url"] is None  # rasm hali tayyor emas

    # Rasm paydo bo'lgach — manzil qaytadi
    rel = dish_rel("V1 cottage cheese with banana")
    (tmp_path / "media" / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "media" / rel).write_bytes(png())
    plan = (await c.get("/api/plan/today", headers=auth())).json()
    assert plan["meals"][0]["image_url"] == f"/media/{rel}"

    # "Yedim" — ratsion taomi bugungi ro'yxatga rasmsiz qo'shiladi (taom fotolari o'chirilgan)
    added = (await c.post("/api/plan/today/meals/0/eat", headers=auth())).json()["added"][0]
    assert added["photo_url"] is None


@pytest.mark.asyncio
async def test_ensure_today_plan_pregenerates(tmp_path, monkeypatch):
    monkeypatch.setattr(services, "PREPARE_TOMORROW_FROM_HOUR", 24)  # ertangisi bu testda tuzilmasin
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path}/s.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = make_sessionmaker(engine)
    from datetime import datetime, timezone
    async with sm() as s:
        s.add(User(id=1, first_name="A"))  # anketa to'ldirilmagan
        s.add(User(id=2, first_name="B", onboarded_at=datetime.now(timezone.utc), sex="male", birth_year=1995,
                   height_cm=180, weight_kg=85, goal="lose", target_weight_kg=78, activity="medium",
                   daily_kcal_goal=2300, protein_goal=150, fat_goal=70, carbs_goal=250))
        await s.commit()
    ai = PlanAI()
    chain = FoodRecognizerChain([ai])
    assert await ensure_today_plan(sm, chain, 1) is False
    assert await ensure_today_plan(sm, chain, 2) is True
    assert await ensure_today_plan(sm, chain, 2) is True  # ikkinchi marta AI chaqirilmaydi
    assert len(ai.prompts) == 1
    async with sm() as s:
        from sqlalchemy import select
        assert len((await s.execute(select(MealPlan))).scalars().all()) == 1
    await engine.dispose()


@pytest.mark.asyncio
async def test_profile_change_resets_untouched_plan(make_client):  # noqa: F811
    ai = PlanAI()
    c = await make_client([ai])
    await onboard(c)
    first = (await c.get("/api/plan/today", headers=auth())).json()
    # Vazn o'zgardi — yangi me'yor; hech narsa yeyilmagan → ratsion yangidan tuziladi
    await c.put("/api/profile", headers=auth(), json={**PROFILE, "weight_kg": 85, "target_weight_kg": 78})
    second = (await c.get("/api/plan/today", headers=auth())).json()
    assert second["meals"][0]["title"] != first["meals"][0]["title"] and len(ai.prompts) == 2

    # Yeyilgan ovqat bo'lsa — ratsion saqlanib qoladi
    await c.post("/api/plan/today/meals/0/eat", headers=auth())
    await c.put("/api/profile", headers=auth(), json={**PROFILE, "weight_kg": 84, "target_weight_kg": 78})
    third = (await c.get("/api/plan/today", headers=auth())).json()
    assert third["meals"][0]["title"] == second["meals"][0]["title"]


@pytest.mark.asyncio
async def test_tomorrow_plan_prepared_in_evening(tmp_path, monkeypatch):
    monkeypatch.setattr(services, "PREPARE_TOMORROW_FROM_HOUR", 0)  # "kechqurun"
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path}/t.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = make_sessionmaker(engine)
    from datetime import datetime, timedelta, timezone
    async with sm() as s:
        s.add(User(id=2, first_name="B", onboarded_at=datetime.now(timezone.utc), sex="male", birth_year=1995,
                   height_cm=180, weight_kg=85, goal="lose", target_weight_kg=78, activity="medium",
                   daily_kcal_goal=2300, protein_goal=150, fat_goal=70, carbs_goal=250))
        await s.commit()
    ai = PlanAI()
    chain = FoodRecognizerChain([ai])
    assert await ensure_today_plan(sm, chain, 2) is True
    assert await ensure_today_plan(sm, chain, 2) is True
    assert len(ai.prompts) == 2  # bugungi + ertangi, qayta chaqirilmaydi
    from sqlalchemy import select
    from app.timeutil import local_today, user_tz
    today = local_today(user_tz("Asia/Tashkent"))
    async with sm() as s:
        days = sorted(r.day for r in (await s.execute(select(MealPlan))).scalars().all())
        assert days == [today, today + timedelta(days=1)]
        user = await s.get(User, 2)
        await services.reset_today_plan_if_untouched(s, user)  # profil o'zgarsa ikkalasi ham o'chadi
        assert (await s.execute(select(MealPlan))).scalars().all() == []
    await engine.dispose()


class VisionPickAI(PickAI):
    async def _call_vision(self, system, user, image, temperature):
        self.images = getattr(self, "images", []) + [image]
        self.prompts.append(user)
        return self.replies.pop(0)


@pytest.mark.asyncio
async def test_ai_looks_at_photos_contact_sheet(tmp_path):
    ai = VisionPickAI(['{"index": 1}'])
    async with httpx.AsyncClient(transport=httpx.MockTransport(_photo_api())) as http:
        w = DishImageWorker(tmp_path, http, chain=FoodRecognizerChain([ai]))
        assert await w.fetch(DishRequest("dishes/v.jpg", "uzbek plov", "Osh"))
    sheet = Image.open(io.BytesIO(ai.images[0]))
    assert sheet.size[0] == 900  # 3 ustunli kollaj
    assert "Tile titles" in ai.prompts[0]
    assert (tmp_path / "dishes/v.jpg").exists() and w.credit("dishes/v.jpg")["creator"] == "author1"


@pytest.mark.asyncio
async def test_ai_generates_image_when_no_photo_found(tmp_path):
    ai = PickAI(['{"index": -1}'])  # hech bir foto mos emas
    seen = []
    photos = _photo_api()

    def api(req):
        if req.url.host == "image.pollinations.ai":
            seen.append(str(req.url))
        return photos(req)

    async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as http:
        w = DishImageWorker(tmp_path, http, chain=FoodRecognizerChain([ai]))
        w.enqueue("dishes/g.jpg", "greek yogurt with almonds", "Yogurt")
        w.start()
        for _ in range(60):
            await asyncio.sleep(0.05)
            if not w.is_pending("dishes/g.jpg"):
                break
        await w.stop()
    assert seen and "homemade" in seen[0] and "yogurt" in seen[0]
    assert Image.open(tmp_path / "dishes/g.jpg").size == (900, 600)
    assert w.credit("dishes/g.jpg")["source"] == "ai"
    assert not w._missed_recently("dishes/g.jpg")


# ---------- Rasmlar bazada (MEDIA_STORAGE=db, Render uchun) ----------

@pytest.mark.asyncio
async def test_meal_photo_stored_in_database(make_client, tmp_path):  # noqa: F811
    c = await make_client(media_storage="db")
    r = await c.post("/api/recognize", files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")}, headers=auth())
    assert r.status_code == 200, r.text
    url = r.json()["saved_meals"][0]["photo_url"]
    assert not (tmp_path / "media" / url.removeprefix("/media/")).exists()  # diskda emas
    got = await c.get(url)
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(got.content)).format == "JPEG"
    assert "max-age" in got.headers["cache-control"]


@pytest.mark.asyncio
async def test_media_route_rejects_bad_paths(make_client):  # noqa: F811
    c = await make_client()
    for bad in ["/media/../../etc/passwd", "/media/meals/x.png", "/media/other/abc.jpg", "/media/meals/nope.jpg"]:
        assert (await c.get(bad)).status_code == 404


@pytest.mark.asyncio
async def test_db_store_survives_restart(tmp_path):
    from app.storage import MediaStore

    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path}/m.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = make_sessionmaker(engine)
    a = MediaStore(None, sm, use_db=True)
    await a.start()
    await a.put("dishes/abc.jpg", b"jpeg", {"creator": "X", "license": "CC BY"})
    await a.put("meals/m1.jpg", b"meal")
    b = MediaStore(None, sm, use_db=True)  # server qayta ishga tushdi
    await b.start()
    assert b.exists("dishes/abc.jpg") and b.meta("dishes/abc.jpg")["creator"] == "X"
    assert await b.read("meals/m1.jpg") == b"meal"
    assert await b.read("meals/none.jpg") is None
    await engine.dispose()


@pytest.mark.asyncio
async def test_confirm_grams_flow_recognize_then_batch_save(client):  # noqa: F811
    # 1) Tanish — saqlanmaydi, lekin rasm saqlanadi va AI taxmini qaytadi
    r = await client.post("/api/recognize?auto_save=false", headers=auth(),
                          files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["saved_meals"] == [] and body["photo"].startswith("meals/")
    item = body["items"][0]
    assert (await client.get("/api/stats/day", headers=auth())).json()["meals"] == []
    # 2) Foydalanuvchi grammni o'zgartirib tasdiqlaydi — shu rasm bilan saqlanadi
    payload = {"items": [{"name": item["name"], "grams": 250, "kcal_100g": item["kcal_100g"],
                          "protein_100g": item["protein_100g"], "fat_100g": item["fat_100g"],
                          "carbs_100g": item["carbs_100g"], "photo": body["photo"]}]}
    r = await client.post("/api/meals/batch", headers=auth(), json=payload)
    assert r.status_code == 201, r.text
    meal = r.json()[0]
    assert meal["grams"] == 250 and meal["kcal"] == pytest.approx(item["kcal_100g"] * 2.5)
    assert meal["photo_url"] == f"/media/{body['photo']}"
    assert (await client.get(meal["photo_url"])).status_code == 200
    day = (await client.get("/api/stats/day", headers=auth())).json()
    assert len(day["meals"]) == 1


@pytest.mark.asyncio
async def test_batch_rejects_foreign_photo_paths(client):  # noqa: F811
    bad = {"items": [{"name": "X", "grams": 100, "kcal_100g": 100, "photo": "dishes/../../etc.jpg"}]}
    assert (await client.post("/api/meals/batch", headers=auth(), json=bad)).status_code == 422
    assert (await client.post("/api/meals/batch", headers=auth(), json={"items": []})).status_code == 422
