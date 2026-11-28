from __future__ import annotations

import pytest

from app.nutrition import calculate_plan
from tests.test_api import auth  # noqa: F401  (fixture'lar conftest orqali emas, import bilan)
from tests.test_api import client, make_client  # noqa: F401

PROFILE = {
    "first_name": "Abubakir", "last_name": "Turg'unov", "sex": "male", "age": 25,
    "height_cm": 180, "weight_kg": 90, "goal": "lose", "target_weight_kg": 80,
    "pace": "normal", "activity": "medium",
}


# ---------- Hisob-kitob ----------

def test_bmr_and_tdee_known_values():
    # Mifflin-St Jeor: 10*90 + 6.25*180 - 5*25 + 5 = 1905
    p = calculate_plan(sex="male", age=25, height_cm=180, weight_kg=90, activity="medium", goal="maintain")
    assert p.bmr == 1905
    assert p.tdee == round(1905 * 1.55)
    assert p.daily_kcal == round(p.tdee / 10) * 10
    assert p.weeks_to_target is None and p.kg_per_week == 0


def test_lose_and_gain_adjust_calories():
    base = dict(sex="male", age=25, height_cm=180, weight_kg=90, activity="medium")
    keep = calculate_plan(**base, goal="maintain").daily_kcal
    lose = calculate_plan(**base, goal="lose", target_weight_kg=80, pace="normal")
    gain = calculate_plan(**base, goal="gain", target_weight_kg=95, pace="normal")
    assert keep - lose.daily_kcal == pytest.approx(550, abs=10)  # 0.5 kg/hafta
    assert gain.daily_kcal > keep
    assert lose.weeks_to_target == 20  # 10 kg / 0.5
    # Makrolar kaloriyaga mos keladi
    assert abs(lose.protein_g * 4 + lose.fat_g * 9 + lose.carbs_g * 4 - lose.daily_kcal) < 15


def test_minimum_calories_floor():
    p = calculate_plan(sex="female", age=60, height_cm=150, weight_kg=50, activity="low",
                       goal="lose", target_weight_kg=45, pace="fast")
    assert p.daily_kcal == 1200 and p.limited_by_minimum
    assert p.kg_per_week < 0.75


# ---------- API ----------

@pytest.mark.asyncio
async def test_new_user_not_onboarded(client):  # noqa: F811
    me = (await client.get("/api/me", headers=auth())).json()
    assert me["onboarded"] is False and me["weight_kg"] is None


@pytest.mark.asyncio
async def test_preview_does_not_save(client):  # noqa: F811
    r = await client.post("/api/profile/preview", headers=auth(), json=PROFILE)
    assert r.status_code == 200 and r.json()["weeks_to_target"] == 20
    assert (await client.get("/api/me", headers=auth())).json()["onboarded"] is False


@pytest.mark.asyncio
async def test_save_profile_sets_goals(client):  # noqa: F811
    r = await client.put("/api/profile", headers=auth(), json=PROFILE)
    assert r.status_code == 200, r.text
    body = r.json()
    me, plan = body["me"], body["plan"]
    assert me["onboarded"] and me["first_name"] == "Abubakir" and me["last_name"] == "Turg'unov"
    assert me["age"] == 25 and me["weight_kg"] == 90 and me["goal"] == "lose"
    assert me["daily_kcal_goal"] == plan["daily_kcal"] and me["protein_goal"] == plan["protein_g"]

    # Telegram'dagi ism ("Ali") anketadagi ismni o'chirmaydi
    me = (await client.get("/api/me", headers=auth())).json()
    assert me["first_name"] == "Abubakir"

    # Qayta saqlash (Sozlamalardan tahrirlash) ham ishlaydi
    r = await client.put("/api/profile", headers=auth(), json={**PROFILE, "goal": "maintain"})
    assert r.json()["me"]["goal"] == "maintain" and r.json()["me"]["target_weight_kg"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("patch", [
    {"goal": "lose", "target_weight_kg": 95},      # ozish, lekin maqsad og'irroq
    {"goal": "gain", "target_weight_kg": 85},      # semirish, lekin maqsad yengilroq
    {"goal": "lose", "target_weight_kg": None},    # maqsad vazni yo'q
    {"height_cm": 50},
    {"age": 5},
    {"first_name": "   "},
    {"activity": "extreme"},
])
async def test_profile_validation(client, patch):  # noqa: F811
    r = await client.put("/api/profile", headers=auth(), json={**PROFILE, **patch})
    assert r.status_code == 422


def test_protein_from_goal_weight_when_obese():
    from app.nutrition import calculate_plan

    obese = calculate_plan(sex="male", age=19, height_cm=178, weight_kg=124, activity="medium", goal="lose",
                           target_weight_kg=100, pace="normal")
    assert obese.daily_kcal == 2960 and obese.protein_g == 180  # 1.8 g × 100 kg (maqsad), 223 emas
    assert abs(obese.protein_g * 4 + obese.fat_g * 9 + obese.carbs_g * 4 - obese.daily_kcal) < 15
    # juda past maqsad bo'lsa ham BMI 25 dagi vazndan (≈79 kg) kam emas
    low_target = calculate_plan(sex="male", age=19, height_cm=178, weight_kg=124, activity="medium", goal="lose",
                                target_weight_kg=70, pace="normal")
    assert low_target.protein_g == round(1.8 * 25 * 1.78 ** 2)
    normal = calculate_plan(sex="male", age=30, height_cm=175, weight_kg=80, activity="medium", goal="lose",
                            target_weight_kg=72, pace="normal")
    assert normal.protein_g == 144  # BMI < 30 — hozirgi vazndan, avvalgidek


@pytest.mark.asyncio
async def test_refresh_protein_goals_updates_only_untouched(tmp_path):
    from datetime import datetime, timezone

    from app.db import Base, make_engine, make_sessionmaker
    from app.models import User
    from app.tracking import refresh_protein_goals

    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path}/p.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = make_sessionmaker(engine)
    now = datetime.now(timezone.utc)
    base = dict(onboarded_at=now, sex="male", birth_year=now.year - 19, height_cm=178, weight_kg=124, goal="lose",
                target_weight_kg=100, pace="normal", activity="medium", daily_kcal_goal=2960, fat_goal=89)
    async with sm() as s:
        s.add(User(id=1, first_name="Eski", protein_goal=223, carbs_goal=317, **base))     # eski formula
        s.add(User(id=2, first_name="Qo'lda", protein_goal=200, carbs_goal=300, **base))   # qo'lda o'zgartirgan
        s.add(User(id=3, first_name="Me'yor", **{**base, "weight_kg": 80, "target_weight_kg": 72},
                   protein_goal=144, carbs_goal=300))                                       # BMI < 30
        await s.commit()
    assert await refresh_protein_goals(sm) == 1
    async with sm() as s:
        u1, u2, u3 = (await s.get(User, 1)), (await s.get(User, 2)), (await s.get(User, 3))
        assert (u1.protein_goal, u1.carbs_goal, u1.daily_kcal_goal) == (180, 360, 2960)
        assert u2.protein_goal == 200 and u3.protein_goal == 144
    assert await refresh_protein_goals(sm) == 0  # ikkinchi marta hech narsa o'zgarmaydi
    await engine.dispose()
