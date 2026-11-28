import json

import pytest

from app.ai import FoodRecognizerChain
from app.ai.base import FoodProvider
from app.ai.prompt import SYSTEM_PROMPT, user_prompt
from app.ai.schemas import FoodItem, FoodResult
from app.food_db import MAX_ITEM_GRAMS, REFS, refine


def item(**kw):
    base = dict(name="X", kcal_100g=100, protein_100g=5, fat_100g=5, carbs_100g=8.75, estimated_grams=200)
    return FoodItem(**{**base, **kw})


def test_ref_overrides_ai_values():
    r = refine(FoodResult(items=[item(name="Osh", ref="osh", kcal_100g=150, protein_100g=1)]))
    it = r.items[0]
    assert (it.kcal_100g, it.protein_100g, it.fat_100g, it.carbs_100g) == (210, 6.5, 10.5, 22)
    assert it.estimated_grams == 200  # gramm AI niki qoladi


def test_unknown_ref_is_dropped_and_values_kept():
    it = refine(FoodResult(items=[item(ref="nomalum")])).items[0]
    assert it.ref is None and it.kcal_100g == 100


def test_inconsistent_kcal_is_fixed_from_macros():
    # 4*10 + 4*10 + 9*10 = 170, AI esa 400 degan
    it = refine(FoodResult(items=[item(kcal_100g=400, protein_100g=10, fat_100g=10, carbs_100g=10)])).items[0]
    assert it.kcal_100g == 170


def test_grams_clamped_and_empty_names_removed():
    r = refine(FoodResult(items=[item(estimated_grams=99999), item(name="  ")]))
    assert len(r.items) == 1 and r.items[0].estimated_grams == MAX_ITEM_GRAMS
    assert refine(FoodResult(items=[item(name=" ")])).is_food is False


def test_reference_table_is_self_consistent():
    for ref in REFS.values():
        calc = 4 * ref.protein + 4 * ref.carbs + 9 * ref.fat
        if ref.kcal > 20:
            assert abs(calc - ref.kcal) / ref.kcal < 0.15, ref.key
        assert ref.key in SYSTEM_PROMPT


def test_user_prompt_hint():
    assert "bu manti" in user_prompt("  bu   manti ")
    assert user_prompt(None) == user_prompt("   ")


class HintProvider(FoodProvider):
    name = "fake"

    def __init__(self):
        super().__init__("k", "m", client=None)  # type: ignore[arg-type]
        self.prompts = []

    async def _call(self, image, mime_type, user_prompt="default"):
        self.prompts.append(user_prompt)
        return json.dumps({"is_food": True, "items": [{"name": "Manti", "ref": "manti", "kcal_100g": 1,
                                                        "estimated_grams": 300}]})


@pytest.mark.asyncio
async def test_hint_reaches_provider():
    p = HintProvider()
    chain = FoodRecognizerChain([p])
    await chain.recognize(b"img")
    out = await chain.recognize(b"img", hint="bu manti, 6 ta")
    assert p.prompts[0] == "default"
    assert "bu manti, 6 ta" in p.prompts[1]
    assert out.result.items[0].ref == "manti"
