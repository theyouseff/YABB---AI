"""Moslashuvchan TDEE: haqiqiy sarf ovqat va vazn tarixidan."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.adaptive import MIN_LOGGED_DAYS, blend, observe
from app.db import utcnow
from app.models import Meal, WeightLog
from tests.test_api import auth, client, make_client  # noqa: F401
from tests.test_plan import onboard

D0 = date(2026, 11, 1)


def _days(n, kcal):
    return {D0 + timedelta(days=i): kcal for i in range(n)}


def test_observe_losing_weight_means_higher_tdee():
    # 21 kun 2000 kkal yedi, 3 hafta ichida 1.5 kg ozdi (0.5 kg/hafta) → sarf ≈ 2000 + 0.5*7700/7 = 2550
    weights = {D0: 90.0, D0 + timedelta(days=7): 89.5, D0 + timedelta(days=14): 89.0, D0 + timedelta(days=21): 88.5}
    obs = observe(_days(21, 2000), weights, goal_kcal=2000)
    assert obs.ready
    assert obs.kg_per_week == -0.5
    assert round(obs.observed_tdee) == 2550
    assert obs.weight == 0.8  # 21+ kun yozilgan va 21 kunlik oraliq — maksimal ulush


def test_observe_gaining_weight_means_lower_tdee():
    weights = {D0: 70.0, D0 + timedelta(days=14): 70.5}
    weights[D0 + timedelta(days=7)] = 70.25
    obs = observe(_days(14, 2800), weights, goal_kcal=2800)
    assert obs.ready and obs.observed_tdee < 2800
    assert 0.3 <= obs.weight < 0.8


def test_observe_not_enough_data():
    weights = {D0: 90.0, D0 + timedelta(days=20): 89.0}  # faqat 2 o'lchov
    assert not observe(_days(21, 2000), weights, 2000).ready
    weights[D0 + timedelta(days=10)] = 89.5
    assert observe(_days(21, 2000), weights, 2000).ready
    # Ovqat kam kunlarda yozilgan
    assert not observe(_days(MIN_LOGGED_DAYS - 1, 2000), weights, 2000).ready
    # Kunlar "to'liq" emas (me'yorning yarmidan kam) — hisobga olinmaydi
    assert observe(_days(21, 700), weights, 2000).logged_days == 0
    # Vazn oralig'i qisqa (10 kun)
    short = {D0: 90.0, D0 + timedelta(days=5): 89.8, D0 + timedelta(days=10): 89.5}
    assert not observe(_days(21, 2000), short, 2000).ready


def test_blend_clamps_to_formula_range():
    assert blend(2500, None, 0.8) == 2500
    assert blend(2000, 2400, 0.5) == 2200
    assert blend(2000, 5000, 1.0) == 2500   # +25% dan oshmaydi
    assert blend(2000, 1000, 1.0) == 1500   # -25% dan kam emas


async def _history(c, kcal_per_day: float, kg_start: float, kg_per_week: float, days: int = 21):
    """Oxirgi `days` kun: har kuni ovqat, har 7 kunda vazn (bugungi o'lchov ham)."""
    now = utcnow()
    async with c._transport.app.state.sessionmaker() as s:
        for i in range(1, days + 1):
            m = Meal(user_id=111, name="Osh", grams=100, kcal_100g=kcal_per_day, eaten_at=now - timedelta(days=i))
            m.recalc()
            s.add(m)
        for k in range(0, days + 1, 7):  # k — boshlanishdan beri kunlar
            kg = kg_start - kg_per_week * k / 7
            s.add(WeightLog(user_id=111, kg=round(kg, 2), created_at=now - timedelta(days=days - k, minutes=5)))
        await s.commit()


@pytest.mark.asyncio
async def test_adaptive_status_collecting(client):  # noqa: F811
    await onboard(client)
    a = (await client.get("/api/weight/adaptive", headers=auth())).json()
    assert a["enabled"] and not a["ready"]
    assert a["formula_tdee"] == a["tdee"]
    assert a["need_logged_days"] == MIN_LOGGED_DAYS and a["logged_days"] == 0


@pytest.mark.asyncio
async def test_adaptive_raises_goal_when_losing_faster_than_formula(client):  # noqa: F811
    me = await onboard(client)
    base_kcal = me["daily_kcal_goal"]
    # Me'yordan ko'p yeb (2600) ham haftasiga 0.7 kg ozyapti → haqiqiy sarf formuladan ancha yuqori
    await _history(client, 2600, 92.1, 0.7)
    r = await client.post("/api/weight", headers=auth(), json={"kg": 90})
    assert r.status_code == 200
    a = (await client.get("/api/weight/adaptive", headers=auth())).json()
    assert a["ready"] and a["observed_tdee"] > a["formula_tdee"]
    assert a["formula_tdee"] < a["tdee"] <= round(a["formula_tdee"] * 1.25) + 1
    assert a["kg_per_week"] < 0 and a["logged_days"] >= 20
    me = (await client.get("/api/me", headers=auth())).json()
    assert me["daily_kcal_goal"] > base_kcal

    # O'chirilsa — me'yor formula bo'yicha
    r = await client.put("/api/weight/adaptive", headers=auth(), json={"enabled": False})
    body = r.json()
    assert r.status_code == 200 and body["me"]["adaptive_enabled"] is False
    assert not body["adaptive"]["ready"] and body["adaptive"]["tdee"] == body["adaptive"]["formula_tdee"]
    assert body["me"]["daily_kcal_goal"] < me["daily_kcal_goal"]

    # Qayta yoqilsa — yana haqiqiy sarf
    body = (await client.put("/api/weight/adaptive", headers=auth(), json={"enabled": True})).json()
    assert body["adaptive"]["ready"] and body["me"]["daily_kcal_goal"] == me["daily_kcal_goal"]
