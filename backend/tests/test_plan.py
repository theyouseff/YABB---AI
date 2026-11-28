from __future__ import annotations

import json

import pytest

from app.ai import ProviderError
from app.ai.base import FoodProvider
from app.mealplan import DayMenu, fit_to_target, parse_menu
from tests.test_api import auth, client, jpeg_bytes, make_client  # noqa: F401
from tests.test_profile import PROFILE


def menu_json(scale: float = 1.0, title_prefix: str = "") -> str:
    def item(name, g, kcal, p, f, c):
        return {"name": name, "grams": g * scale, "kcal": kcal * scale, "p": p * scale, "f": f * scale, "c": c * scale}
    return json.dumps({
        "meals": [
            {"type": "breakfast", "title": f"{title_prefix}Tvorogli nonushta", "time": "08:00", "note": "Aralashtiring.",
             "photo_query": f"{title_prefix}cottage cheese with banana", "steps": ["Tvorogni soling.", "Banan qo'shing."],
             "items": [item("Tvorog 5%", 200, 240, 34, 10, 6), item("Banan", 120, 107, 1, 0, 27)]},
            {"type": "lunch", "title": f"{title_prefix}Tovuq va grechka", "time": "13:00",
             "items": [item("Tovuq ko'kragi", 200, 330, 62, 7, 0), item("Grechka", 200, 220, 8, 2, 42)]},
            {"type": "snack", "title": f"{title_prefix}Qatiq", "items": [item("Qatiq", 250, 150, 8, 5, 12)]},
            {"type": "dinner", "title": f"{title_prefix}Baliq va salat", "time": "19:00",
             "items": [item("Baliq", 200, 300, 40, 14, 0), item("Salat", 200, 80, 2, 4, 8)]},
        ],
        "tips": ["Ko'p suv iching", "10 000 qadam yuring"],
    })


class PlanAI(FoodProvider):
    """Ratsion uchun soxta AI: har chaqiruvda boshqa sarlavhali menyu qaytaradi va promptlarni yozib boradi."""

    def __init__(self, name="planai", replies=None, fail=False):
        super().__init__("k", "plan-model", client=None)  # type: ignore[arg-type]
        self.name, self.fail, self.prompts = name, fail, []
        self.replies = replies

    async def _call(self, image, mime_type):
        raise ProviderError(self.name, "rasm yo'q")

    async def _call_text(self, system, user, temperature, json_output=True):
        self.prompts.append(user)
        if self.fail:
            raise ProviderError(self.name, "503")
        if self.replies:
            return self.replies.pop(0)
        return menu_json(scale=1.6, title_prefix=f"V{len(self.prompts)} ")


# ---------- Tahlil va moslash ----------

def test_parse_menu_ok_and_requires_main_meals():
    menu = parse_menu(menu_json())
    assert len(menu.meals) == 4 and menu.kcal == pytest.approx(1427)
    bad = json.loads(menu_json())
    bad["meals"] = [m for m in bad["meals"] if m["type"] != "dinner"]
    with pytest.raises(ValueError, match="dinner"):
        parse_menu(json.dumps(bad))
    with pytest.raises(ValueError):
        parse_menu("bilmadim")


def test_fit_to_target_scales_portions():
    menu = parse_menu(menu_json())
    fitted = fit_to_target(menu, 1700)
    assert abs(fitted.kcal - 1700) / 1700 < 0.03
    assert all(it.grams % 5 == 0 for m in fitted.meals for it in m.items)
    # Kichik farq bo'lsa o'zgartirilmaydi
    assert fit_to_target(menu, 1450) is menu


# ---------- API ----------

async def onboard(c):
    r = await c.put("/api/profile", headers=auth(), json=PROFILE)
    assert r.status_code == 200
    return r.json()["me"]


@pytest.mark.asyncio
async def test_plan_requires_profile(make_client):  # noqa: F811
    c = await make_client([PlanAI()])
    r = await c.get("/api/plan/today", headers=auth())
    assert r.status_code == 409 and "profil" in r.json()["detail"]


@pytest.mark.asyncio
async def test_plan_generated_once_and_cached(make_client):  # noqa: F811
    ai = PlanAI()
    c = await make_client([ai])
    me = await onboard(c)

    r = await c.get("/api/plan/today", headers=auth())
    assert r.status_code == 200, r.text
    plan = r.json()
    assert [m["type"] for m in plan["meals"]] == ["breakfast", "lunch", "snack", "dinner"]
    assert plan["meals"][0]["label"] == "Nonushta" and plan["tips"]
    assert plan["variants_left"] == 3
    # Porsiyalar kunlik me'yorga moslangan
    assert abs(plan["total_kcal"] - me["daily_kcal_goal"]) <= me["daily_kcal_goal"] * 0.06

    # Prompt profil ma'lumotlarini o'z ichiga oladi
    assert "90 kg" in ai.prompts[0] and "lose" in ai.prompts[0] and str(me["daily_kcal_goal"]) in ai.prompts[0]

    # Ikkinchi so'rov AI'ni chaqirmaydi
    again = (await c.get("/api/plan/today", headers=auth())).json()
    assert len(ai.prompts) == 1 and again["meals"][0]["title"] == plan["meals"][0]["title"]


@pytest.mark.asyncio
async def test_regenerate_avoids_previous_and_is_limited(make_client):  # noqa: F811
    ai = PlanAI()
    c = await make_client([ai])
    await onboard(c)
    first = (await c.get("/api/plan/today", headers=auth())).json()

    second = (await c.post("/api/plan/today/regenerate", headers=auth())).json()
    assert second["meals"][0]["title"] != first["meals"][0]["title"]
    assert "V1 Tvorogli nonushta" in ai.prompts[1]  # oldingi taomlar takrorlanmasin
    assert second["variants_left"] == 2

    for left in (1, 0):
        assert (await c.post("/api/plan/today/regenerate", headers=auth())).json()["variants_left"] == left
    r = await c.post("/api/plan/today/regenerate", headers=auth())
    assert r.status_code == 429


@pytest.mark.asyncio
async def test_eat_adds_to_today_once(make_client):  # noqa: F811
    c = await make_client([PlanAI()])
    await onboard(c)
    plan = (await c.get("/api/plan/today", headers=auth())).json()
    lunch = plan["meals"][1]

    r = await c.post("/api/plan/today/meals/1/eat", headers=auth())
    body = r.json()
    # Butun tushlik bitta yozuv bo'lib qo'shiladi
    assert [m["name"] for m in body["added"]] == [lunch["title"]]
    assert body["added"][0]["source"] == "plan"
    assert body["added"][0]["grams"] == round(sum(it["grams"] for it in lunch["items"]))
    assert body["plan"]["meals"][1]["eaten"] is True
    day = (await c.get("/api/stats/day", headers=auth())).json()
    assert day["totals"]["kcal"] == pytest.approx(lunch["kcal"], abs=2)

    # Ikkinchi marta qo'shilmaydi
    r = await c.post("/api/plan/today/meals/1/eat", headers=auth())
    assert r.json()["added"] == []
    assert (await c.post("/api/plan/today/meals/9/eat", headers=auth())).status_code == 404


@pytest.mark.asyncio
async def test_plan_fallback_and_photo_limit_not_affected(make_client):  # noqa: F811
    broken = PlanAI("broken", replies=['{"meals": []}'])  # yaroqsiz menyu → keyingisiga o'tadi
    good = PlanAI("good")
    c = await make_client([broken, good], daily_ai_limit=1)
    await onboard(c)
    plan = (await c.get("/api/plan/today", headers=auth())).json()
    assert plan["provider"] == "good"
    # Ratsion tuzish rasm tahlili limitiga (1 ta) kirmaydi — rasm baribir tahlilga yuboriladi
    r = await c.post("/api/recognize", headers=auth(), files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code != 429


@pytest.mark.asyncio
async def test_plan_all_failed(make_client):  # noqa: F811
    c = await make_client([PlanAI(fail=True)])
    await onboard(c)
    assert (await c.get("/api/plan/today", headers=auth())).status_code == 503


def test_day_menu_roundtrip():
    menu = parse_menu(menu_json())
    assert DayMenu.model_validate_json(menu.model_dump_json()).kcal == menu.kcal


def test_steps_accept_dicts_and_text():
    data = json.loads(menu_json())
    data["meals"][0]["steps"] = [{"step": "Birinchi."}, {"text": "Ikkinchi."}]
    data["meals"][1]["steps"] = "Bir.\nIkki."
    menu = parse_menu(json.dumps(data))
    assert menu.meals[0].steps == ["Birinchi.", "Ikkinchi."] and menu.meals[1].steps == ["Bir.", "Ikki."]


@pytest.mark.asyncio
async def test_plan_from_own_products(make_client):  # noqa: F811
    ai = PlanAI()
    c = await make_client([ai])
    await onboard(c)
    first = (await c.get("/api/plan/today", headers=auth())).json()
    assert first["products"] is None
    r = await c.post("/api/plan/today/from-products", json={"products": "tuxum, guruch, tovuq,  kartoshka"},
                     headers=auth())
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["products"] == "tuxum, guruch, tovuq, kartoshka"
    assert plan["variants_left"] == first["variants_left"] - 1
    assert "AVAILABLE PRODUCTS" in ai.prompts[-1] and "tuxum, guruch" in ai.prompts[-1]
    assert "Recently eaten" not in ai.prompts[-1]
    # saqlangan — qayta ochilganda ham mahsulotlar ro'yxati ko'rinadi
    assert (await c.get("/api/plan/today", headers=auth())).json()["products"] == plan["products"]
    bad = await c.post("/api/plan/today/from-products", json={"products": " "}, headers=auth())
    assert bad.status_code == 422


# ---------- Tezlik: tayyor variant, oqim, fonda tayyorlash ----------

@pytest.mark.asyncio
async def test_regenerate_swaps_pregenerated_variant_instantly(make_client):  # noqa: F811
    from app.services import ensure_next_variant

    ai = PlanAI()
    c = await make_client([ai])
    await onboard(c)
    first = (await c.get("/api/plan/today", headers=auth())).json()
    app = c._transport.app  # type: ignore[attr-defined]
    assert await ensure_next_variant(app.state.sessionmaker, app.state.chain, 111) is True
    assert await ensure_next_variant(app.state.sessionmaker, app.state.chain, 111) is False  # allaqachon bor
    calls = len(ai.prompts)
    r = await c.post("/api/plan/today/regenerate", headers=auth())
    assert r.status_code == 200
    assert len(ai.prompts) == calls  # AI chaqirilmadi — tayyor variant almashtirildi
    plan = r.json()
    assert plan["variants_left"] == first["variants_left"] - 1
    assert plan["meals"][0]["title"] != first["meals"][0]["title"]


@pytest.mark.asyncio
async def test_plan_stream_emits_meals_then_plan(make_client):  # noqa: F811
    ai = PlanAI()
    c = await make_client([ai])
    await onboard(c)
    await c.get("/api/plan/today", headers=auth())
    r = await c.post("/api/plan/today/stream", json={"products": "tuxum, tovuq, guruch"}, headers=auth())
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in r.text.splitlines() if line.strip()]
    kinds = [e["type"] for e in events]
    assert kinds[-1] == "plan" and kinds.count("meal") == len(events[-1]["plan"]["meals"])
    assert events[0]["meal"]["title"] and events[0]["meal"]["kcal"] > 0
    assert events[-1]["plan"]["products"] == "tuxum, tovuq, guruch"
    assert "AVAILABLE PRODUCTS" in ai.prompts[-1]


@pytest.mark.asyncio
async def test_plan_stream_uses_ready_variant_and_reports_limits(make_client):  # noqa: F811
    from app.services import ensure_next_variant

    ai = PlanAI()
    c = await make_client([ai])
    await onboard(c)
    await c.get("/api/plan/today", headers=auth())
    app = c._transport.app  # type: ignore[attr-defined]
    await ensure_next_variant(app.state.sessionmaker, app.state.chain, 111)
    r = await c.post("/api/plan/today/stream", json={}, headers=auth())
    events = [json.loads(line) for line in r.text.splitlines() if line.strip()]
    assert [e["type"] for e in events] == ["plan"]  # darhol, oqimsiz
    for _ in range(3):
        await c.post("/api/plan/today/regenerate", headers=auth())
    r = await c.post("/api/plan/today/stream", json={}, headers=auth())
    assert r.status_code == 429


def test_meal_stream_parser_handles_chunks_and_strings():
    from app.mealplan import MealStreamParser

    doc = json.dumps({"meals": [{"type": "breakfast", "title": "A {x}", "steps": ['a "q" }']},
                                {"type": "lunch", "title": "B"}], "tips": ["t"]})
    p, got = MealStreamParser(), []
    for i in range(0, len(doc), 5):
        got += p.feed(doc[i:i + 5])
    assert [g["title"] for g in got] == ["A {x}", "B"] and p.done


def test_chain_prefer_puts_fast_models_first():
    from app.ai import FoodRecognizerChain

    a, b, c3 = PlanAI("x"), PlanAI("y"), PlanAI("z")
    a.model, b.model, c3.model = "big", "lite", "lite2"
    chain = FoodRecognizerChain([a, b, c3]).prefer(["lite", "lite2"])
    assert [p.model for p in chain.providers] == ["lite", "lite2", "big"]
