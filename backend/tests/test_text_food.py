from __future__ import annotations

import json

import pytest

from app.ai import ProviderError
from app.ai.base import FoodProvider
from tests.test_api import auth, make_client  # noqa: F401

SOMSA = {"is_food": True, "items": [
    {"name": "Somsa (2 ta)", "name_en": "Samsa", "confidence": 0.85, "kcal_100g": 330, "protein_100g": 11,
     "fat_100g": 19, "carbs_100g": 29, "estimated_grams": 180},
    {"name": "Choy (shakarsiz)", "name_en": "Tea", "confidence": 0.9, "kcal_100g": 1, "protein_100g": 0,
     "fat_100g": 0, "carbs_100g": 0.2, "estimated_grams": 150},
]}


class TextAI(FoodProvider):
    def __init__(self, reply=SOMSA):
        super().__init__("k", "text-model", client=None)  # type: ignore[arg-type]
        self.name, self.reply, self.prompts = "textai", reply, []

    async def _call(self, image, mime_type):
        raise ProviderError(self.name, "rasm yo'q")

    async def _call_text(self, system, user, temperature, json_output=True):
        self.prompts.append((system, user))
        return json.dumps(self.reply)


@pytest.mark.asyncio
async def test_text_food_saved_like_photo(make_client):  # noqa: F811
    ai = TextAI()
    c = await make_client([ai])
    r = await c.post("/api/recognize/text", json={"text": "  2 ta somsa,   1 piyola choy "}, headers=auth())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["is_food"] and len(body["saved_meals"]) == 2
    somsa = body["saved_meals"][0]
    assert somsa["name"] == "Somsa (2 ta)" and somsa["grams"] == 180 and somsa["kcal"] == pytest.approx(594)
    assert somsa["photo_url"] is None and somsa["source"] == "ai"
    assert body["today_totals"]["kcal"] == pytest.approx(595.5)
    system, user = ai.prompts[0]
    assert "DESCRIBES in words" in system and user == "2 ta somsa, 1 piyola choy"
    day = (await c.get("/api/stats/day", headers=auth())).json()
    assert len(day["meals"]) == 2


@pytest.mark.asyncio
async def test_text_not_food_and_validation(make_client):  # noqa: F811
    c = await make_client([TextAI({"is_food": False, "items": []})])
    r = await c.post("/api/recognize/text", json={"text": "salom qalaysan"}, headers=auth())
    assert r.status_code == 200 and r.json()["is_food"] is False and r.json()["saved_meals"] == []
    assert (await c.post("/api/recognize/text", json={"text": " "}, headers=auth())).status_code == 422


@pytest.mark.asyncio
async def test_text_counts_toward_daily_limit(make_client):  # noqa: F811
    c = await make_client([TextAI()], daily_ai_limit=1)
    assert (await c.post("/api/recognize/text", json={"text": "osh"}, headers=auth())).status_code == 200
    assert (await c.post("/api/recognize/text", json={"text": "osh"}, headers=auth())).status_code == 429
