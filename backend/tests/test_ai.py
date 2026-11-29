from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.ai import AllProvidersFailed, FoodRecognizerChain, ProviderError
from app.ai.base import FoodProvider, parse_food_json
from app.ai.factory import build_providers
from app.ai.gemini import GeminiProvider
from app.ai.openai_compat import GroqProvider, OpenRouterProvider
from app.ai.schemas import FoodItem
from app.config import Settings

OSH = {
    "is_food": True,
    "items": [
        {
            "name": "Osh",
            "name_en": "Plov",
            "confidence": 0.9,
            "kcal_100g": 200,
            "protein_100g": 6,
            "fat_100g": 10,
            "carbs_100g": 22,
            "estimated_grams": 350,
        }
    ],
}


# ---------- JSON parsing ----------

def test_parse_plain_json():
    r = parse_food_json(json.dumps(OSH), "t")
    assert r.items[0].name == "Osh"


def test_parse_fenced_json_with_text():
    text = "Mana natija:\n```json\n" + json.dumps(OSH) + "\n```\nYoqimli ishtaha!"
    assert parse_food_json(text, "t").items[0].kcal_100g == 200


def test_parse_list_and_percent_confidence():
    item = dict(OSH["items"][0], confidence=85)
    r = parse_food_json(json.dumps([item]), "t")
    assert r.is_food and r.items[0].confidence == pytest.approx(0.85)


def test_parse_garbage_raises():
    with pytest.raises(ProviderError):
        parse_food_json("kechirasiz, bilmayman", "t")


def test_nutrition_scaling():
    item = FoodItem(**OSH["items"][0])
    n = item.nutrition_for(250)
    assert (n.kcal, n.protein, n.fat, n.carbs) == (500, 15, 25, 55)


# ---------- Fallback zanjiri ----------

class FakeProvider(FoodProvider):
    def __init__(self, name, behaviour):
        super().__init__("k", f"{name}-model", client=None)  # type: ignore[arg-type]
        self.name = name
        self.behaviour = behaviour
        self.calls = 0

    async def _call(self, image, mime_type):
        self.calls += 1
        if self.behaviour == "fail":
            raise ProviderError(self.name, "429 limit")
        if self.behaviour == "slow":
            await asyncio.sleep(1)
        if self.behaviour == "crash":
            raise RuntimeError("bug")
        return json.dumps(OSH)


@pytest.mark.asyncio
async def test_primary_used_when_ok():
    a, b = FakeProvider("a", "ok"), FakeProvider("b", "ok")
    out = await FoodRecognizerChain([a, b]).recognize(b"img")
    assert out.result.provider == "a" and b.calls == 0


@pytest.mark.asyncio
async def test_falls_back_on_error_timeout_and_crash():
    a, b, c = FakeProvider("a", "fail"), FakeProvider("b", "slow"), FakeProvider("c", "crash")
    d = FakeProvider("d", "ok")
    out = await FoodRecognizerChain([a, b, c, d], timeout_seconds=0.1).recognize(b"img")
    assert out.result.provider == "d"
    assert [x.ok for x in out.attempts] == [False, False, False, True]


@pytest.mark.asyncio
async def test_all_fail():
    with pytest.raises(AllProvidersFailed) as e:
        await FoodRecognizerChain([FakeProvider("a", "fail")]).recognize(b"img")
    assert len(e.value.attempts) == 1


@pytest.mark.asyncio
async def test_no_providers():
    with pytest.raises(AllProvidersFailed):
        await FoodRecognizerChain([]).recognize(b"img")


# ---------- Haqiqiy HTTP formatlari (mock server) ----------

def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_gemini_request_and_response():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"] = str(req.url)
        seen["key"] = req.headers["x-goog-api-key"]
        body = json.loads(req.content)
        seen["mime"] = body["contents"][0]["parts"][0]["inline_data"]["mime_type"]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(OSH)}]}}]})

    async with _client(handler) as c:
        r = await GeminiProvider("KEY", "gemini-x", c).recognize(b"img", "image/png")
    assert "gemini-x:generateContent" in seen["url"] and seen["key"] == "KEY"
    assert seen["mime"] == "image/png"
    assert r.provider == "gemini" and r.model == "gemini-x"


@pytest.mark.asyncio
@pytest.mark.parametrize("cls,host,json_mode", [
    (GroqProvider, "api.groq.com", True),
    (OpenRouterProvider, "openrouter.ai", False),
])
async def test_openai_compat_request(cls, host, json_mode):
    seen = {}

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        seen.update(host=req.url.host, auth=req.headers["authorization"], body=body)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(OSH)}}]})

    async with _client(handler) as c:
        r = await cls("KEY", "m", c).recognize(b"img")
    assert seen["host"] == host and seen["auth"] == "Bearer KEY"
    assert seen["body"]["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert ("response_format" in seen["body"]) is json_mode
    assert r.items[0].name == "Osh"


@pytest.mark.asyncio
async def test_http_429_becomes_provider_error():
    async with _client(lambda req: httpx.Response(429, text="rate limit")) as c:
        with pytest.raises(ProviderError, match="429"):
            await GroqProvider("KEY", "m", c).recognize(b"img")


def test_factory_skips_missing_keys_and_respects_order():
    s = Settings(
        _env_file=None,
        gemini_api_key="",
        groq_api_key="g",
        openrouter_api_key="o",
        ai_provider_order="openrouter, groq, gemini",
    )
    names = [p.name for p in build_providers(s, client=None)]  # type: ignore[arg-type]
    assert names == ["openrouter"] * 3 + ["groq"]  # OpenRouter: 2 ta belgilangan model + tasodifiy bepul


def test_factory_multiple_models_per_provider():
    s = Settings(_env_file=None, gemini_api_key="g", groq_api_key="", openrouter_api_key="",
                 gemini_model="m1, m2", ai_provider_order="gemini")
    assert [(p.name, p.model) for p in build_providers(s, client=None)] == [("gemini", "m1"), ("gemini", "m2")]  # type: ignore[arg-type]


def test_factory_multiple_keys_strongest_model_first():
    s = Settings(_env_file=None, gemini_api_key="k1, k2", gemini_model="strong,lite", ai_provider_order="gemini")
    got = [(p.model, p.api_key) for p in build_providers(s, client=None)]  # type: ignore[arg-type]
    assert got == [("strong", "k1"), ("strong", "k2"), ("lite", "k1"), ("lite", "k2")]


def test_openrouter_pinned_models():
    from app.config import OPENROUTER_PINNED

    legacy = Settings(_env_file=None, openrouter_api_key="o", openrouter_model="openrouter/free",
                      ai_provider_order="openrouter")
    assert [p.model for p in build_providers(legacy, client=None)] == OPENROUTER_PINNED + ["openrouter/free"]  # type: ignore[arg-type]
    custom = Settings(_env_file=None, openrouter_api_key="o", openrouter_model="a/b:free", ai_provider_order="openrouter")
    assert [p.model for p in build_providers(custom, client=None)] == ["a/b:free"]  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_slow_fallback_gets_longer_timeout():
    class Slow(FakeProvider):
        recognize_timeout = 0.5

        async def _call(self, image, mime_type):
            await asyncio.sleep(0.2)  # zanjir vaqtidan (0.1) uzoq, lekin o'z vaqtidan qisqa
            return json.dumps(OSH)

    fast_fail = FakeProvider("a", "slow")
    out = await FoodRecognizerChain([fast_fail, Slow("b", "ok")], timeout_seconds=0.1).recognize(b"img")
    assert out.result.provider == "b" and [a.ok for a in out.attempts] == [False, True]
