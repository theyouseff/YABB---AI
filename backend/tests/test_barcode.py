"""Shtrix kod: Open Food Facts, o'z bazamiz va yorliqni AI bilan o'qish."""
from __future__ import annotations

import json

import pytest

import app.barcode as barcode
from app.ai.base import FoodProvider
from app.barcode import parse_label, parse_off
from tests.test_api import auth, jpeg_bytes, make_client  # noqa: F401

COLA = {"status": 1, "product": {
    "product_name": "Coca-Cola", "brands": "Coca-Cola, The Coca-Cola Company", "product_quantity": "330",
    "image_front_small_url": "https://images.openfoodfacts.org/x.jpg",
    "nutriments": {"energy-kcal_100g": 42, "proteins_100g": 0, "fat_100g": 0, "carbohydrates_100g": 10.6},
}}


def test_parse_off():
    p = parse_off(COLA)
    assert p["name"] == "Coca-Cola" and p["brand"] == "Coca-Cola"
    assert p["kcal_100g"] == 42 and p["carbs_100g"] == 10.6 and p["package_g"] == 330
    # Faqat kJ berilgan
    only_kj = {"status": 1, "product": {"product_name_ru": "Кефир", "nutriments": {"energy_100g": 222}}}
    assert parse_off(only_kj)["kcal_100g"] == 53.1 and parse_off(only_kj)["name"] == "Кефир"
    # Kaloriyasiz mahsulot va topilmagan
    assert parse_off({"status": 1, "product": {"product_name": "X", "nutriments": {}}}) is None
    assert parse_off({"status": 0}) is None


def test_parse_label_fills_kcal_from_macros():
    r = parse_label(json.dumps({"name": "Tvorog", "protein_100g": 17, "fat_100g": 5, "carbs_100g": 3}))
    assert r.kcal_100g == 125
    r = parse_label('```json\n{"is_food": false}\n```')
    assert r.is_food is False


class LabelAI(FoodProvider):
    name = "label"

    def __init__(self, reply):
        super().__init__("k", "m", client=None)  # type: ignore[arg-type]
        self.reply = reply
        self.calls = 0

    async def _call(self, image, mime_type):
        raise AssertionError("ishlatilmasligi kerak")

    async def _call_vision(self, system, user, image, temperature):
        self.calls += 1
        return json.dumps(self.reply)


@pytest.mark.asyncio
async def test_lookup_off_then_cache(make_client, monkeypatch):  # noqa: F811
    calls = []

    async def fake_fetch(client, code):
        calls.append(code)
        return parse_off(COLA) if code == "5449000000996" else None

    monkeypatch.setattr(barcode, "fetch_off", fake_fetch)
    c = await make_client([])
    r = await c.get("/api/barcode/5449000000996", headers=auth())
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Coca-Cola" and body["source"] == "off" and body["suggested_grams"] == 330
    # Ikkinchi marta — bazadan (Open Food Facts'ga so'rov ketmaydi)
    assert (await c.get("/api/barcode/5449000000996", headers=auth())).status_code == 200
    assert calls == ["5449000000996"]

    # Topilmagan kod ham bir muddat eslab qolinadi
    assert (await c.get("/api/barcode/4780000000001", headers=auth())).status_code == 404
    assert (await c.get("/api/barcode/4780000000001", headers=auth())).status_code == 404
    assert calls.count("4780000000001") == 1

    assert (await c.get("/api/barcode/12ab", headers=auth())).status_code == 422
    assert (await c.get("/api/barcode/5449000000996")).status_code == 401


@pytest.mark.asyncio
async def test_label_saves_product_for_everyone(make_client, monkeypatch):  # noqa: F811
    async def no_off(client, code):
        return None

    monkeypatch.setattr(barcode, "fetch_off", no_off)
    ai = LabelAI({"is_food": True, "name": "Nestle kefir 2.5%", "brand": "Nestle", "kcal_100g": 53,
                  "protein_100g": 2.9, "fat_100g": 2.5, "carbs_100g": 4, "package_g": 450})
    c = await make_client([ai])
    code = "4780000000002"
    assert (await c.get(f"/api/barcode/{code}", headers=auth())).status_code == 404

    r = await c.post(f"/api/barcode/{code}/label", headers=auth(), files={"photo": ("l.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Nestle kefir 2.5%" and body["source"] == "label" and body["suggested_grams"] == 450
    assert ai.calls == 1

    # Boshqa foydalanuvchi ham endi darhol topadi
    r = await c.get(f"/api/barcode/{code}", headers=auth(222))
    assert r.status_code == 200 and r.json()["kcal_100g"] == 53

    # Barcode orqali saqlash
    r = await c.post("/api/meals/batch", headers=auth(), json={"items": [{
        "name": body["name"], "grams": 200, "kcal_100g": 53, "protein_100g": 2.9, "fat_100g": 2.5,
        "carbs_100g": 4, "source": "barcode"}]})
    assert r.status_code in (200, 201) and r.json()[0]["kcal"] == 106


@pytest.mark.asyncio
async def test_label_unreadable(make_client, monkeypatch):  # noqa: F811
    c = await make_client([LabelAI({"is_food": False})])
    r = await c.post("/api/barcode/47800000000031/label", headers=auth(),
                     files={"photo": ("l.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 422 and "o'qib bo'lmadi" in r.json()["detail"]


@pytest.mark.asyncio
async def test_identify_prefers_web_page_values(make_client, monkeypatch):  # noqa: F811
    async def web(client, key, models, code):
        return barcode.LabelResult(name="Musaffo kefir 2.5%", brand="Musaffo", kcal_100g=53, protein_100g=2.9,
                                   fat_100g=2.5, carbs_100g=4, package_g=900, estimated=False)

    monkeypatch.setattr(barcode, "web_search", web)
    ai = LabelAI({"found": True, "estimated": True, "name": "Kefir", "kcal_100g": 60})
    c = await make_client([ai])
    r = await c.post("/api/barcode/4780000000005/identify", headers=auth(),
                     files={"photo": ("f.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "web" and body["name"] == "Musaffo kefir 2.5%" and body["kcal_100g"] == 53
    # Endi bazada — keyingi skanerda AI'siz
    assert (await c.get("/api/barcode/4780000000005", headers=auth(222))).json()["source"] == "web"


@pytest.mark.asyncio
async def test_identify_falls_back_to_photo(make_client, monkeypatch):  # noqa: F811
    async def web(client, key, models, code):
        return None

    monkeypatch.setattr(barcode, "web_search", web)
    ai = LabelAI({"found": True, "estimated": True, "name": "Choco Pie", "brand": "Orion", "kcal_100g": 440,
                  "protein_100g": 4.5, "fat_100g": 17, "carbs_100g": 67, "package_g": 30})
    c = await make_client([ai])
    r = await c.post("/api/barcode/4780000000006/identify", headers=auth(),
                     files={"photo": ("f.jpg", jpeg_bytes(), "image/jpeg")})
    body = r.json()
    assert r.status_code == 200 and body["source"] == "guess" and body["suggested_grams"] == 30

    # Rasm ham, internet ham yo'q — 404
    r = await c.post("/api/barcode/4780000000007/identify", headers=auth())
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_web_search_parses_groq_reply(monkeypatch):
    import httpx

    def handler(request):
        assert b"browser_search" in request.content
        return httpx.Response(200, json={"choices": [{"message": {"content":
            '{"found": true, "name": "Nutella", "brand": "Ferrero", "kcal_100g": 539, "protein_100g": 6.3, '
            '"fat_100g": 30.9, "carbs_100g": 57.5, "package_g": 400, "nutrition_from": "page"}'}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        r = await barcode.web_search(client, "KEY", ["m"], "3017620422003")
    assert r.name == "Nutella" and r.kcal_100g == 539 and r.estimated is False

    def limited(request):
        return httpx.Response(429, json={"error": {}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(limited)) as client:
        assert await barcode.web_search(client, "KEY", ["a", "b"], "3017620422003") is None


@pytest.mark.asyncio
async def test_identify_conflict_becomes_estimate(make_client, monkeypatch):  # noqa: F811
    async def web(client, key, models, code):  # internet noto'g'ri variantni topgan: 13 kkal
        return barcode.LabelResult(name="Cola", kcal_100g=12.7, carbs_100g=3.2, estimated=False)

    monkeypatch.setattr(barcode, "web_search", web)
    ai = LabelAI({"found": True, "estimated": False, "name": "Coca-Cola", "kcal_100g": 42, "carbs_100g": 10.6})
    c = await make_client([ai])
    r = await c.post("/api/barcode/4780000000009/identify", headers=auth(),
                     files={"photo": ("f.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 200 and r.json()["source"] == "guess"


def test_agree():
    assert barcode.agree(42, 44) and barcode.agree(5, 18) and not barcode.agree(12.7, 42)


@pytest.mark.asyncio
async def test_seed_load_rules(make_client, tmp_path):  # noqa: F811
    import csv
    import gzip

    from app.barcode_seed import load_seed
    from app.models import BarcodeProduct

    c = await make_client([])
    sm = c._transport.app.state.sessionmaker
    async with sm() as s:
        s.add_all([
            BarcodeProduct(code="4600000000001", source="web", name="Noto'g'ri", kcal_100g=13),
            BarcodeProduct(code="4600000000002", source="label", name="Yorliqdan", kcal_100g=99),
        ])
        await s.commit()
    path = tmp_path / "seed.csv.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["code", "name", "brand", "kcal_100g", "protein_100g", "fat_100g", "carbs_100g", "package_g", "serving_g"])
        w.writerow(["4600000000001", "Cola", "Coca-Cola", 42, 0, 0, 10.6, 330, ""])
        w.writerow(["4600000000002", "Boshqa", "", 50, 1, 1, 9, "", ""])
        w.writerow(["4600000000003", "Yangi", "", 100, 5, 5, 8.75, "", ""])
    assert await load_seed(sm, path) == 3
    assert await load_seed(sm, path) == 0  # shu versiya qayta yuklanmaydi
    async with sm() as s:
        web = await s.get(BarcodeProduct, "4600000000001")
        label = await s.get(BarcodeProduct, "4600000000002")
        new = await s.get(BarcodeProduct, "4600000000003")
        assert (web.source, web.kcal_100g, web.package_g) == ("off", 42, 330)
        assert (label.source, label.kcal_100g) == ("label", 99)  # yorliqqa tegilmaydi
        assert new.source == "off" and new.serving_g is None
