"""Suv, vazn va "Men" sozlamalari (kun yakuni hisoboti, suv me'yori)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from app.db import utcnow
from app.models import WeightLog
from app.nutrition import calculate_plan
from app.tracking import water_goal_ml
from tests.test_api import auth, client, make_client  # noqa: F401
from tests.test_plan import PlanAI, onboard
from tests.test_profile import PROFILE


def _sessionmaker(c):
    return c._transport.app.state.sessionmaker


# ---------- Men ----------

def test_water_goal_formula():
    assert water_goal_ml(None) == 2000
    assert water_goal_ml(90) == 3250  # 35*90 = 3150 → 3250 (250 ga yaxlitlangan)
    assert water_goal_ml(70) == 2500  # 2450 → 2500
    assert water_goal_ml(30) == 1500  # pastki chegara
    assert water_goal_ml(200) == 4000  # yuqori chegara


@pytest.mark.asyncio
async def test_me_summary_toggle_and_water_goal(client):  # noqa: F811
    me = (await client.get("/api/me", headers=auth())).json()
    assert me["summary_enabled"] is True and me["water_goal_ml"] == 2000

    r = await client.patch("/api/me", headers=auth(), json={"summary_enabled": False})
    assert r.status_code == 200 and r.json()["summary_enabled"] is False
    # null — e'tiborsiz qoldiriladi (ustun NULL bo'la olmaydi)
    r = await client.patch("/api/me", headers=auth(), json={"summary_enabled": None})
    assert r.status_code == 200 and r.json()["summary_enabled"] is False
    assert (await client.get("/api/me", headers=auth())).json()["summary_enabled"] is False

    me = await onboard(client)
    assert me["water_goal_ml"] == 3250


# ---------- Suv ----------

@pytest.mark.asyncio
async def test_water_add_and_undo_floor(client):  # noqa: F811
    r = await client.get("/api/water/today", headers=auth())
    assert r.status_code == 200
    w = r.json()
    assert w["ml"] == 0 and w["goal_ml"] == 2000 and w["date"]

    for _ in range(3):
        w = (await client.post("/api/water", headers=auth(), json={"ml": 250})).json()
    assert w["ml"] == 750
    w = (await client.post("/api/water", headers=auth(), json={"ml": -250})).json()
    assert w["ml"] == 500

    # Jami 0 dan pastga tushmaydi, keyingi qo'shish 0 dan boshlanadi
    w = (await client.post("/api/water", headers=auth(), json={"ml": -1000})).json()
    assert w["ml"] == 0
    w = (await client.post("/api/water", headers=auth(), json={"ml": -250})).json()
    assert w["ml"] == 0
    w = (await client.post("/api/water", headers=auth(), json={"ml": 250})).json()
    assert w["ml"] == 250
    assert (await client.get("/api/water/today", headers=auth())).json()["ml"] == 250

    # Boshqa foydalanuvchining suvi alohida
    assert (await client.get("/api/water/today", headers=auth(222))).json()["ml"] == 0


@pytest.mark.asyncio
async def test_water_validation(client):  # noqa: F811
    for bad in (0, 1001, -1001, "ko'p"):
        r = await client.post("/api/water", headers=auth(), json={"ml": bad})
        assert r.status_code == 422, bad
    assert (await client.post("/api/water", json={"ml": 250})).status_code == 401


# ---------- Vazn ----------

@pytest.mark.asyncio
async def test_weight_recomputes_goals(make_client):  # noqa: F811
    c = await make_client([PlanAI()])
    me = await onboard(c)  # 90 kg, maqsad 80 kg (ozish)

    r = await c.post("/api/weight", headers=auth(), json={"kg": 85})
    assert r.status_code == 200, r.text
    body = r.json()
    expected = calculate_plan(sex="male", age=25, height_cm=180, weight_kg=85, activity="medium",
                              goal="lose", target_weight_kg=80, pace="normal")
    assert body["me"]["weight_kg"] == 85
    assert body["me"]["daily_kcal_goal"] == expected.daily_kcal != me["daily_kcal_goal"]
    assert body["me"]["protein_goal"] == expected.protein_g
    assert body["me"]["fat_goal"] == expected.fat_g and body["me"]["carbs_goal"] == expected.carbs_g
    assert body["me"]["goal"] == "lose"
    w = body["weight"]
    assert w["current_kg"] == 85 and w["target_kg"] == 80
    assert [e["kg"] for e in w["entries"]] == [85]  # bir kunda — oxirgi o'lchov

    # Maqsaddan o'tib ketdi — "saqlash" rejimida hisoblanadi, xato bermaydi
    body = (await c.post("/api/weight", headers=auth(), json={"kg": 79})).json()
    keep = calculate_plan(sex="male", age=25, height_cm=180, weight_kg=79, activity="medium", goal="maintain")
    assert body["me"]["daily_kcal_goal"] == keep.daily_kcal and body["me"]["goal"] == "lose"


@pytest.mark.asyncio
async def test_weight_history_one_entry_per_day(make_client):  # noqa: F811
    c = await make_client([PlanAI()])
    await onboard(c)
    now = utcnow()
    async with _sessionmaker(c)() as s:
        s.add_all([
            WeightLog(user_id=111, kg=95, created_at=now - timedelta(days=200)),  # oraliqdan tashqarida
            WeightLog(user_id=111, kg=93, created_at=now - timedelta(days=10, hours=1)),
            WeightLog(user_id=111, kg=92, created_at=now - timedelta(days=10)),
            WeightLog(user_id=111, kg=91, created_at=now - timedelta(days=3)),
        ])
        await s.commit()
    await c.post("/api/weight", headers=auth(), json={"kg": 88.5})

    w = (await c.get("/api/weight", headers=auth())).json()
    assert [e["kg"] for e in w["entries"]] == [92, 91, 88.5]
    assert w["start_kg"] == 92 and w["current_kg"] == 88.5 and w["target_kg"] == 80
    dates = [e["date"] for e in w["entries"]]
    assert dates == sorted(dates) and len(set(dates)) == 3

    w = (await c.get("/api/weight?days=365", headers=auth())).json()
    assert w["start_kg"] == 95
    w = (await c.get("/api/weight?days=1", headers=auth())).json()
    assert [e["kg"] for e in w["entries"]] == [88.5]


@pytest.mark.asyncio
async def test_weight_validation_and_not_onboarded(client):  # noqa: F811
    for bad in (29, 301, "x"):
        assert (await client.post("/api/weight", headers=auth(), json={"kg": bad})).status_code == 422
    for bad in (0, 366):
        assert (await client.get(f"/api/weight?days={bad}", headers=auth())).status_code == 422

    empty = (await client.get("/api/weight", headers=auth())).json()
    assert empty == {"current_kg": None, "start_kg": None, "target_kg": None, "entries": []}

    # Anketa to'ldirilmagan — vazn saqlanadi, me'yor o'zgarmaydi
    body = (await client.post("/api/weight", headers=auth(), json={"kg": 70})).json()
    assert body["me"]["weight_kg"] == 70 and body["me"]["daily_kcal_goal"] == 2000
    assert body["me"]["water_goal_ml"] == 2500
    assert [e["kg"] for e in body["weight"]["entries"]] == [70]


@pytest.mark.asyncio
async def test_profile_weight_logged_and_legacy_seed(make_client):  # noqa: F811
    c = await make_client([PlanAI()])
    await onboard(c)
    w = (await c.get("/api/weight", headers=auth())).json()
    assert [e["kg"] for e in w["entries"]] == [90] and w["start_kg"] == 90
    # Vazn o'zgarmasa takror yozilmaydi
    await c.put("/api/profile", headers=auth(), json=PROFILE)
    async with _sessionmaker(c)() as s:
        from sqlalchemy import func, select
        assert (await s.execute(select(func.count()).select_from(WeightLog))).scalar_one() == 1

    # Eski foydalanuvchi: tarix bo'sh — birinchi o'lchovda anketadagi vazn boshlang'ich nuqta bo'ladi
    from sqlalchemy import delete
    from app.models import User
    async with _sessionmaker(c)() as s:
        await s.execute(delete(WeightLog))
        user = await s.get(User, 111)
        user.onboarded_at = utcnow() - timedelta(days=5)
        await s.commit()
    w = (await c.post("/api/weight", headers=auth(), json={"kg": 88})).json()["weight"]
    assert [e["kg"] for e in w["entries"]] == [90, 88] and w["start_kg"] == 90
