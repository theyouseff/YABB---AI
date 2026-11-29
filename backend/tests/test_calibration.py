"""Shaxsiy porsiya moslashtirish: foydalanuvchi tuzatishlaridan o'rganish."""
from __future__ import annotations

import json

import pytest

from app.ai.base import FoodProvider
from tests.test_api import auth, jpeg_bytes, make_client  # noqa: F401


class OshAI(FoodProvider):
    name = "fake"

    def __init__(self):
        super().__init__("k", "m", client=None)  # type: ignore[arg-type]

    async def _call(self, image, mime_type, user_prompt=""):
        return json.dumps({"is_food": True, "items": [
            {"name": "Osh", "ref": "osh", "kcal_100g": 1, "estimated_grams": 300, "confidence": 0.9},
            {"name": "Salat", "kcal_100g": 30, "protein_100g": 1, "fat_100g": 1, "carbs_100g": 5, "estimated_grams": 100},
        ]})


async def _recognize(c):
    r = await c.post("/api/recognize?auto_save=false", headers=auth(),
                     files={"photo": ("o.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 200, r.text
    return {i["name"]: i for i in r.json()["items"]}


async def _save(c, grams, ai_grams):
    r = await c.post("/api/meals/batch", headers=auth(), json={"items": [{
        "name": "Osh", "grams": grams, "kcal_100g": 210, "source": "ai", "ref": "osh", "ai_grams": ai_grams}]})
    assert r.status_code == 201, r.text


@pytest.mark.asyncio
async def test_portions_learn_from_corrections(make_client):  # noqa: F811
    c = await make_client([OshAI()])
    items = await _recognize(c)
    osh = items["Osh"]
    assert osh["suggested_grams"] == 300 and osh["ai_grams"] == 300 and not osh["calibrated"]
    assert osh["ref"] == "osh" and osh["kcal_100g"] == 210  # jadvaldan

    await _save(c, 450, 300)  # bitta tuzatish — hali qo'llanmaydi
    assert (await _recognize(c))["Osh"]["suggested_grams"] == 300
    await _save(c, 450, 300)  # ikkinchi — endi odat
    items = await _recognize(c)
    assert items["Osh"]["suggested_grams"] == 450 and items["Osh"]["calibrated"]
    assert items["Osh"]["ai_grams"] == 300  # xom taxmin o'zgarmaydi — tuzatishlar ko'paytirilib ketmaydi
    assert items["Salat"]["suggested_grams"] == 100 and not items["Salat"]["calibrated"]  # boshqa taom — tegilmaydi

    # Boshqa foydalanuvchiga ta'sir qilmaydi
    r = await c.post("/api/recognize?auto_save=false", headers=auth(222),
                     files={"photo": ("o.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.json()["items"][0]["suggested_grams"] == 300


@pytest.mark.asyncio
async def test_extreme_correction_is_clamped(make_client):  # noqa: F811
    c = await make_client([OshAI()])
    for _ in range(3):
        await _save(c, 5000, 300)  # xato kiritish (5 kg osh)
    assert (await _recognize(c))["Osh"]["suggested_grams"] == 540  # ×1.8 dan oshmaydi
