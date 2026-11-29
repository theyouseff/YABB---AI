from __future__ import annotations

import pytest

from app.ai import ProviderError
from app.ai.base import FoodProvider
from app.trainer import parse_reply, to_telegram_html
from tests.test_api import MEAL, auth, client, make_client  # noqa: F401
from tests.test_plan import PlanAI, onboard


class TrainerAI(FoodProvider):
    def __init__(self, reply="**Yaxshi savol!**\n- Ko'proq oqsil yeng\n- 8000 qadam yuring", fail=False):
        super().__init__("k", "trainer", client=None)  # type: ignore[arg-type]
        self.name, self.reply, self.fail = "trainer", reply, fail
        self.calls = []

    async def _call(self, image, mime_type):
        raise ProviderError(self.name, "-")

    async def _call_text(self, system, user, temperature, json_output=True):
        self.calls.append({"system": system, "user": user, "json": json_output})
        if self.fail:
            raise ProviderError(self.name, "503")
        return self.reply


def test_parse_reply_and_telegram_html():
    assert parse_reply("Trener: Salom!\n## Reja\nMatn") == "Salom!\nReja\nMatn"
    with pytest.raises(ValueError):
        parse_reply("  ")
    html = to_telegram_html("**Muhim** <tag>\n- bir\n- ikki")
    assert html == "<b>Muhim</b> &lt;tag&gt;\n• bir\n• ikki"


@pytest.mark.asyncio
async def test_chat_uses_profile_and_today(make_client):  # noqa: F811
    ai = TrainerAI()
    c = await make_client([ai])
    await onboard(c)
    await c.post("/api/meals", headers=auth(), json=MEAL)  # 300 g osh

    r = await c.post("/api/chat", headers=auth(), json={"text": "Kechqurun nima yesam bo'ladi?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["question"]["role"] == "user" and body["reply"]["role"] == "assistant"
    assert "Ko'proq oqsil" in body["reply"]["content"]

    call = ai.calls[0]
    assert call["json"] is False  # chat — oddiy matn, JSON emas
    prompt = call["user"]
    assert "90 kg" in prompt and "ozish" in prompt          # profil
    assert "Osh 300 g" in prompt and "600 kkal" in prompt  # bugun yegani
    assert "Kechqurun nima yesam" in prompt

    # Ikkinchi savolda oldingi suhbat ham yuboriladi
    await c.post("/api/chat", headers=auth(), json={"text": "Rahmat, yana?"})
    assert "OLDINGI SUHBAT" in ai.calls[1]["user"] and "Kechqurun nima yesam" in ai.calls[1]["user"]

    hist = (await c.get("/api/chat", headers=auth())).json()
    assert [m["role"] for m in hist] == ["user", "assistant", "user", "assistant"]

    assert (await c.delete("/api/chat", headers=auth())).status_code == 204
    assert (await c.get("/api/chat", headers=auth())).json() == []


@pytest.mark.asyncio
async def test_chat_context_includes_plan(make_client):  # noqa: F811
    trainer, planner = TrainerAI(), PlanAI()

    class Both(FoodProvider):
        name = "both"

        def __init__(self):
            super().__init__("k", "m", client=None)  # type: ignore[arg-type]

        async def _call(self, image, mime_type):
            raise ProviderError("both", "-")

        async def _call_text(self, system, user, temperature, json_output=True):
            target = trainer if not json_output else planner
            return await target._call_text(system, user, temperature, json_output)

    c = await make_client([Both()])
    await onboard(c)
    await c.get("/api/plan/today", headers=auth())
    await c.post("/api/chat", headers=auth(), json={"text": "Rejam qanday?"})
    assert "Bugungi ratsion: Nonushta 08:00 — V1 Tvorogli nonushta" in trainer.calls[0]["user"]


@pytest.mark.asyncio
async def test_chat_errors(make_client):  # noqa: F811
    c = await make_client([TrainerAI(fail=True)])
    r = await c.post("/api/chat", headers=auth(), json={"text": "Salom"})
    assert r.status_code == 503
    # Savol saqlanib qoladi
    assert [m["role"] for m in (await c.get("/api/chat", headers=auth())).json()] == ["user"]
    assert (await c.post("/api/chat", headers=auth(), json={"text": ""})).status_code == 422


@pytest.mark.asyncio
async def test_chat_daily_limit(make_client, monkeypatch):  # noqa: F811
    import app.services as services
    monkeypatch.setattr(services, "DAILY_CHAT_LIMIT", 2)
    c = await make_client([TrainerAI()])
    for _ in range(2):
        assert (await c.post("/api/chat", headers=auth(), json={"text": "?"})).status_code == 200
    assert (await c.post("/api/chat", headers=auth(), json={"text": "?"})).status_code == 429


def test_trainer_and_plan_prompts_include_knowledge_base():
    from app.knowledge import KNOWLEDGE, SOURCES
    from app.mealplan import SYSTEM_PROMPT as PLAN
    from app.trainer import SYSTEM_PROMPT as TRAINER

    from app.knowledge import knowledge_for
    from app.mealplan import plan_system_prompt
    from app.trainer import system_prompt

    assert KNOWLEDGE in TRAINER and "Evidence rules" in PLAN
    assert "JSST 2020" in KNOWLEDGE and all(v.startswith("https://") for v in SOURCES.values())
    # Maqsadga qarab faqat kerakli bo'lim — ixcham (bepul AI limiti uchun)
    lose, gain = system_prompt("lose"), system_prompt("gain")
    assert "OZISH" in lose and "VAZN OLISH" not in lose
    assert "VAZN OLISH" in gain and "DIETFITS" not in gain
    assert knowledge_for(None) == KNOWLEDGE
    assert len(lose) < 9000 and len(gain) < 9000
    assert "Muscle gain day" in plan_system_prompt("gain") and "Fat loss day" in plan_system_prompt("lose")
