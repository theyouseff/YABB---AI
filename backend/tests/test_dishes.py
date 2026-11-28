"""Sevimli taomlar va retseptlar (ratsion tarixidan)."""
from __future__ import annotations

from datetime import timedelta

import pytest
import pytest_asyncio

from app.mealplan import parse_menu
from app.media import dish_key, dish_rel
from app.models import MealPlan
from app.timeutil import local_today, user_tz
from tests.test_api import auth, client, make_client  # noqa: F401
from tests.test_media import png
from tests.test_plan import PlanAI, menu_json, onboard


def _sessionmaker(c):
    return c._transport.app.state.sessionmaker


async def _add_history(c, user_id=111, **days_prefix):
    """O'tgan kunlar ratsionlari: {"d3": "Eski "} → 3 kun oldin "Eski ..." taomlari."""
    today = local_today(user_tz("Asia/Tashkent"))
    async with _sessionmaker(c)() as s:
        for name, prefix in days_prefix.items():
            s.add(MealPlan(user_id=user_id, day=today - timedelta(days=int(name[1:])),
                           menu_json=parse_menu(menu_json(title_prefix=prefix)).model_dump_json()))
        await s.commit()
    return today


@pytest_asyncio.fixture
async def planned(make_client):  # noqa: F811
    c = await make_client([PlanAI()])
    await onboard(c)
    plan = (await c.get("/api/plan/today", headers=auth())).json()
    return c, plan


# ---------- Sevimlilar ----------

@pytest.mark.asyncio
async def test_plan_meal_key_and_favorite_flow(planned):
    c, plan = planned
    breakfast = plan["meals"][0]
    assert breakfast["key"] == dish_key("V1 cottage cheese with banana")
    assert plan["meals"][1]["key"] == dish_key("V1 Tovuq va grechka")
    assert all(m["favorite_id"] is None for m in plan["meals"])

    r = await c.post("/api/favorites", headers=auth(), json={"plan_index": 0})
    assert r.status_code == 200, r.text
    fav = r.json()
    assert fav["key"] == breakfast["key"] and fav["title"] == breakfast["title"]
    assert fav["type"] == "breakfast" and fav["label"] == "Nonushta"
    assert fav["kcal"] == breakfast["kcal"] and fav["protein"] == breakfast["protein"]
    assert fav["items"] == breakfast["items"] and fav["steps"] == breakfast["steps"]
    assert fav["note"] == breakfast["note"] and isinstance(fav["favorite_id"], int)
    assert fav["last_date"] is None

    # Idempotent — o'sha yozuv qaytadi
    again = (await c.post("/api/favorites", headers=auth(), json={"plan_index": 0})).json()
    assert again["favorite_id"] == fav["favorite_id"]

    # Bugungi ratsionda belgilangan
    plan = (await c.get("/api/plan/today", headers=auth())).json()
    assert plan["meals"][0]["favorite_id"] == fav["favorite_id"] and plan["meals"][1]["favorite_id"] is None

    await c.post("/api/favorites", headers=auth(), json={"plan_index": 2})
    favs = (await c.get("/api/favorites", headers=auth())).json()
    assert [f["type"] for f in favs] == ["snack", "breakfast"]  # yangisi birinchi

    assert (await c.delete(f"/api/favorites/{fav['favorite_id']}", headers=auth())).status_code == 204
    assert [f["type"] for f in (await c.get("/api/favorites", headers=auth())).json()] == ["snack"]
    assert (await c.get("/api/plan/today", headers=auth())).json()["meals"][0]["favorite_id"] is None
    assert (await c.delete(f"/api/favorites/{fav['favorite_id']}", headers=auth())).status_code == 404


@pytest.mark.asyncio
async def test_favorite_validation(planned):
    c, _ = planned
    for body in ({}, {"plan_index": 0, "recipe_key": "abc"}, {"plan_index": -1}):
        assert (await c.post("/api/favorites", headers=auth(), json=body)).status_code == 422, body
    assert (await c.post("/api/favorites", headers=auth(), json={"plan_index": 9})).status_code == 404
    assert (await c.post("/api/favorites", headers=auth(), json={"recipe_key": "nope"})).status_code == 404
    # Ratsion yo'q (anketa to'ldirilmagan foydalanuvchi)
    assert (await c.post("/api/favorites", headers=auth(222), json={"plan_index": 0})).status_code == 404


@pytest.mark.asyncio
async def test_favorite_eat_logs_one_meal(planned):
    c, plan = planned
    lunch = plan["meals"][1]
    fav = (await c.post("/api/favorites", headers=auth(), json={"plan_index": 1})).json()

    r = await c.post(f"/api/favorites/{fav['favorite_id']}/eat", headers=auth())
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["added"]) == 1
    meal = body["added"][0]
    assert meal["name"] == lunch["title"] and meal["source"] == "plan"
    assert meal["grams"] == round(sum(it["grams"] for it in lunch["items"]))
    assert meal["photo_url"] == f"/media/{dish_rel('V1 Tovuq va grechka')}"
    assert body["day"]["totals"]["kcal"] == pytest.approx(lunch["kcal"], abs=2)
    assert [m["id"] for m in body["day"]["meals"]] == [meal["id"]]

    # Sevimlidan qayta-qayta yeyish mumkin (ratsiondagi "Yedim"dan farqli)
    body = (await c.post(f"/api/favorites/{fav['favorite_id']}/eat", headers=auth())).json()
    assert len(body["day"]["meals"]) == 2
    # Ratsiondagi "yeyilgan" belgisi o'zgarmaydi
    assert (await c.get("/api/plan/today", headers=auth())).json()["meals"][1]["eaten"] is False


@pytest.mark.asyncio
async def test_favorite_ownership(planned):
    c, _ = planned
    fav = (await c.post("/api/favorites", headers=auth(), json={"plan_index": 0})).json()
    fid = fav["favorite_id"]

    other = auth(222)
    assert (await c.get("/api/favorites", headers=other)).json() == []
    assert (await c.delete(f"/api/favorites/{fid}", headers=other)).status_code == 404
    assert (await c.post(f"/api/favorites/{fid}/eat", headers=other)).status_code == 404
    assert (await c.get("/api/stats/day", headers=other)).json()["meals"] == []
    # Egasida joyida
    assert [f["favorite_id"] for f in (await c.get("/api/favorites", headers=auth())).json()] == [fid]
    assert (await c.post("/api/favorites/99999/eat", headers=auth())).status_code == 404


@pytest.mark.asyncio
async def test_favorite_image_url_uses_dish_images(planned, tmp_path):
    c, _ = planned
    fav = (await c.post("/api/favorites", headers=auth(), json={"plan_index": 0})).json()
    assert fav["image_url"] is None
    rel = dish_rel("V1 cottage cheese with banana")
    (tmp_path / "media" / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "media" / rel).write_bytes(png())
    favs = (await c.get("/api/favorites", headers=auth())).json()
    assert favs[0]["image_url"] == f"/media/{rel}"
    recipes = (await c.get("/api/recipes", headers=auth())).json()
    assert next(r for r in recipes if r["key"] == fav["key"])["image_url"] == f"/media/{rel}"


# ---------- Retseptlar ----------

@pytest.mark.asyncio
async def test_recipes_distinct_newest_first_and_search(planned):
    c, plan = planned
    today = await _add_history(c, d2="", d5="", d30="Eski ", d120="Juda eski ")

    recipes = (await c.get("/api/recipes", headers=auth())).json()
    titles = [r["title"] for r in recipes]
    # Bugungi (V1) + takrorlanmas "" (2 va 5 kun oldin) + "Eski"; 120 kunlik kirmaydi
    assert len(titles) == 12 and len(set(r["key"] for r in recipes)) == 12
    assert titles[:4] == [m["title"] for m in plan["meals"]]
    assert not any(t.startswith("Juda") for t in titles)
    plain = next(r for r in recipes if r["title"] == "Tovuq va grechka")
    assert plain["last_date"] == str(today - timedelta(days=2))
    assert recipes[0]["last_date"] == str(today) and recipes[-1]["title"].startswith("Eski ")
    assert plain["label"] == "Tushlik" and plain["steps"] == [] and plain["favorite_id"] is None

    # Qidiruv: sarlavha yoki masalliq, katta-kichik harfga qaramay
    found = (await c.get("/api/recipes?q=GRECHKA", headers=auth())).json()
    assert {r["title"] for r in found} == {"V1 Tovuq va grechka", "Tovuq va grechka", "Eski Tovuq va grechka"}
    found = (await c.get("/api/recipes?q=banan", headers=auth())).json()  # faqat masalliqda
    assert all(r["type"] == "breakfast" for r in found) and len(found) == 3
    assert (await c.get("/api/recipes?q=pitsa", headers=auth())).json() == []
    assert len((await c.get("/api/recipes?limit=5", headers=auth())).json()) == 5
    assert (await c.get("/api/recipes?limit=0", headers=auth())).status_code == 422

    # Boshqa foydalanuvchining tarixi ko'rinmaydi
    assert (await c.get("/api/recipes", headers=auth(222))).json() == []


@pytest.mark.asyncio
async def test_recipe_favorite_and_eat(planned):
    c, _ = planned
    await _add_history(c, d7="Eski ")
    recipes = (await c.get("/api/recipes?q=eski baliq", headers=auth())).json()
    assert len(recipes) == 1
    key = recipes[0]["key"]

    fav = (await c.post("/api/favorites", headers=auth(), json={"recipe_key": key})).json()
    assert fav["title"] == "Eski Baliq va salat" and fav["key"] == key
    recipes = (await c.get("/api/recipes?q=eski baliq", headers=auth())).json()
    assert recipes[0]["favorite_id"] == fav["favorite_id"]

    r = await c.post(f"/api/recipes/{key}/eat", headers=auth())
    assert r.status_code == 200, r.text
    body = r.json()
    assert [m["name"] for m in body["added"]] == ["Eski Baliq va salat"]
    assert body["added"][0]["source"] == "plan" and body["day"]["totals"]["kcal"] == pytest.approx(380, abs=2)

    assert (await c.post("/api/recipes/nope/eat", headers=auth())).status_code == 404
    # Boshqa foydalanuvchi birovning tarixidagi taomni yeya olmaydi
    assert (await c.post(f"/api/recipes/{key}/eat", headers=auth(222))).status_code == 404


@pytest.mark.asyncio
async def test_plan_eat_unchanged_with_favorites(planned):
    c, plan = planned
    fav = (await c.post("/api/favorites", headers=auth(), json={"plan_index": 1})).json()
    body = (await c.post("/api/plan/today/meals/1/eat", headers=auth())).json()
    assert [m["name"] for m in body["added"]] == [plan["meals"][1]["title"]]
    assert body["plan"]["meals"][1]["eaten"] is True
    assert body["plan"]["meals"][1]["favorite_id"] == fav["favorite_id"]
    assert (await c.post("/api/plan/today/meals/1/eat", headers=auth())).json()["added"] == []


@pytest.mark.asyncio
async def test_recipes_enqueue_missing_photos(planned):
    c, _ = planned
    await _add_history(c, d3="Eski ")
    images = c._transport.app.state.images
    images.enabled = True  # ishchi ishga tushmaydi — faqat navbatni tekshiramiz
    recipes = (await c.get("/api/recipes?q=eski", headers=auth())).json()
    assert len(recipes) == 4
    assert images.is_pending(dish_rel("Eski cottage cheese with banana"))
    assert images.is_pending(dish_rel("Eski Baliq va salat"))
    assert all(r["image_url"] is None for r in recipes)
