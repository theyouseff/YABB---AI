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
    assert lose.kg_per_week == pytest.approx(0.68, abs=0.01)  # vaznning 0.75% i haftasiga
    assert keep - lose.daily_kcal == pytest.approx(740, abs=10)
    assert gain.daily_kcal > keep
    assert lose.weeks_to_target == 16  # foiz bo'yicha: vazn kamaygan sari tezlik ham kamayadi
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
    assert r.status_code == 200 and r.json()["weeks_to_target"] == 16
    opts = r.json()["options"]
    assert [o["pace"] for o in opts] == ["slow", "normal", "fast"]
    assert opts[0]["daily_kcal"] > opts[1]["daily_kcal"] > opts[2]["daily_kcal"]
    assert opts[1]["daily_kcal"] == r.json()["daily_kcal"]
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
    assert obese.daily_kcal == 2260 and obese.protein_g == 180  # 1.8 g × 100 kg (maqsad), 223 emas
    assert obese.tdee == pytest.approx(2262 * 1.45, abs=2)  # semizlikda ehtiyotkor faollik koeffitsienti
    assert abs(obese.protein_g * 4 + obese.fat_g * 9 + obese.carbs_g * 4 - obese.daily_kcal) < 15
    # juda past maqsad bo'lsa ham BMI 25 dagi vazndan (≈79 kg) kam emas
    low_target = calculate_plan(sex="male", age=19, height_cm=178, weight_kg=124, activity="medium", goal="lose",
                                target_weight_kg=70, pace="normal")
    assert low_target.protein_g == round(1.8 * 25 * 1.78 ** 2)
    normal = calculate_plan(sex="male", age=30, height_cm=175, weight_kg=80, activity="medium", goal="lose",
                            target_weight_kg=72, pace="normal")
    assert normal.protein_g == 144  # BMI < 30 — hozirgi vazndan, avvalgidek


def test_pace_is_percent_of_weight_with_safety_caps():
    from app.nutrition import pace_options

    heavy = pace_options(sex="male", age=19, height_cm=178, weight_kg=124, activity="medium", goal="lose",
                         target_weight_kg=100)
    assert [o["daily_kcal"] for o in heavy] == [2600, 2260, 2130]
    assert heavy[2]["limited"] and heavy[2]["kg_per_week"] < 1.24  # 35% kamomad chegarasi
    light = pace_options(sex="male", age=25, height_cm=175, weight_kg=70, activity="medium", goal="lose",
                         target_weight_kg=65)
    assert light[0]["kg_per_week"] == pytest.approx(0.35, abs=0.01)
    fast = calculate_plan(sex="male", age=19, height_cm=178, weight_kg=124, activity="medium", goal="lose",
                          target_weight_kg=100, pace="fast")
    assert fast.protein_g == 200  # tez ozishda 2.0 g/kg


def test_gain_type_muscle_vs_mass():
    base = dict(sex="male", age=25, height_cm=175, weight_kg=65, activity="medium", goal="gain",
                target_weight_kg=72, pace="normal")
    muscle = calculate_plan(**base, gain_type="muscle")
    mass = calculate_plan(**base, gain_type="mass")
    assert muscle.kg_per_week == 0.3 and mass.kg_per_week == 0.4  # mushak — sekinroq, yog' kam
    assert muscle.daily_kcal < mass.daily_kcal
    assert muscle.protein_g == 130 and mass.protein_g == 104  # 2.0 vs 1.6 g/kg
    for p in (muscle, mass):
        assert abs(p.protein_g * 4 + p.fat_g * 9 + p.carbs_g * 4 - p.daily_kcal) < 15


@pytest.mark.asyncio
async def test_profile_saves_gain_type_and_preview_options(client):  # noqa: F811
    gain = {**PROFILE, "weight_kg": 65, "goal": "gain", "target_weight_kg": 72, "gain_type": "mass"}
    prev = (await client.post("/api/profile/preview", headers=auth(), json=gain)).json()
    assert [o["kg_per_week"] for o in prev["options"]] == [0.25, 0.4, 0.5]
    me = (await client.put("/api/profile", headers=auth(), json=gain)).json()["me"]
    assert me["gain_type"] == "mass"
    me = (await client.put("/api/profile", headers=auth(), json=PROFILE)).json()["me"]  # ozishga o'tdi
    assert me["gain_type"] is None


def test_meal_plan_prompt_knows_gain_type():
    from types import SimpleNamespace

    from app.mealplan import goal_text

    assert "MUSCLE" in goal_text(SimpleNamespace(goal="gain", gain_type="muscle"))
    assert "overall body weight" in goal_text(SimpleNamespace(goal="gain", gain_type="mass"))
    assert goal_text(SimpleNamespace(goal="lose", gain_type=None)).startswith("lose")
