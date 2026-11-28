"""Open Food Facts'dan shtrix kod bazasini yig'ish (O'zbekiston va qo'shni bozorlar mahsulotlari).

Faqat ozuqaviy qiymati to'liq va o'zaro mos keladigan mahsulotlar olinadi:
- kkal, oqsil, yog', uglevod — hammasi 100 g uchun berilgan va aql chegarasida;
- 4·oqsil + 4·uglevod + 9·yog' kaloriyadan ko'pi bilan 25% farq qiladi (xato kiritilganlar chiqib ketadi);
- nomi bor, kodi 8–14 raqam.
Natija: data/barcodes_off.csv.gz — server ishga tushganda bazaga yuklanadi (app/barcode_seed.py).

Ishga tushirish:  .venv/bin/python -m scripts.build_barcode_seed
Ma'lumot litsenziyasi: Open Database License (ODbL), © Open Food Facts mualliflari — https://openfoodfacts.org
"""
from __future__ import annotations

import csv
import gzip
import re
import sys
import time
from pathlib import Path
from typing import Dict, Iterator, List, Optional

import httpx

SEARCH_URL = "https://search.openfoodfacts.org/search"
USER_AGENT = "KaloriyaAI/1.0 (Telegram Mini App; +https://yabb-ai.vercel.app)"
FIELDS = "code,product_name,brands,product_quantity,serving_quantity,nutriments,lang"
PAGE_SIZE = 100
MAX_RESULTS = 9500  # qidiruv bitta so'rovda ~10 000 tadan ortig'ini sahifalamaydi — bo'lib olamiz
COUNTRIES = [
    "uzbekistan", "kazakhstan", "kyrgyzstan", "tajikistan", "turkmenistan", "russia", "belarus", "ukraine",
    "turkey", "azerbaijan", "georgia", "armenia", "iran", "united-arab-emirates",
]
OUT = Path(__file__).resolve().parent.parent / "data" / "barcodes_off.csv.gz"
COLUMNS = ["code", "name", "brand", "kcal_100g", "protein_100g", "fat_100g", "carbs_100g", "package_g", "serving_g"]


def num(v) -> Optional[float]:
    try:
        f = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return f if f == f else None  # NaN emas


def clean_brand(brand: str) -> str:
    """"xx:bibigo" / "en:nestle" (teg ko'rinishi) → "bibigo" / "nestle"."""
    return re.sub(r"^[a-z]{2}:", "", (brand or "").strip())[:100]


def clean(hit: dict) -> Optional[Dict[str, object]]:
    code = str(hit.get("code") or "").strip()
    if not (code.isdigit() and 8 <= len(code) <= 14):
        return None
    name = hit.get("product_name")
    if isinstance(name, dict):  # tilga qarab: {"ru": "...", "en": "..."}
        name = next((name.get(k) for k in ("uz", "ru", "en", hit.get("lang") or "", "main") if name.get(k)), None) \
            or next(iter(name.values()), None)
    name = " ".join(str(name or "").split())[:200]
    if len(name) < 2:
        return None
    n = hit.get("nutriments") or {}
    kcal, p, f, c = (num(n.get(k)) for k in ("energy-kcal_100g", "proteins_100g", "fat_100g", "carbohydrates_100g"))
    if None in (kcal, p, f, c):
        return None
    if not (0 <= kcal <= 900 and 0 <= p <= 100 and 0 <= f <= 100 and 0 <= c <= 100 and p + f + c <= 101):
        return None
    calc = 4 * p + 4 * c + 9 * f
    if abs(calc - kcal) > max(0.25 * kcal, 15):
        return None  # ichki ziddiyat — kiritishda xato bo'lgan
    brands = hit.get("brands")
    brand = (brands[0] if isinstance(brands, list) and brands else str(brands or "").split(",")[0]).strip()
    brand = clean_brand(brand)
    package, serving = num(hit.get("product_quantity")), num(hit.get("serving_quantity"))
    return {
        "code": code, "name": name, "brand": brand or "",
        "kcal_100g": round(kcal, 1), "protein_100g": round(p, 2), "fat_100g": round(f, 2), "carbs_100g": round(c, 2),
        "package_g": round(package) if package and 1 <= package <= 50000 else "",
        "serving_g": round(serving) if serving and 1 <= serving <= 2000 else "",
    }


class Client:
    def __init__(self):
        self.http = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60)

    def get(self, q: str, page: int, size: int) -> dict:
        for attempt in range(5):
            try:
                r = self.http.get(SEARCH_URL, params={"q": q, "page": page, "page_size": size, "fields": FIELDS})
                if r.status_code == 200:
                    return r.json()
                print(f"  HTTP {r.status_code}, qayta…", file=sys.stderr)
            except httpx.HTTPError as e:
                print(f"  {e!r}, qayta…", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
        raise RuntimeError(f"so'rov bajarilmadi: {q} p{page}")

    def count(self, q: str) -> int:
        d = self.get(q, 1, 1)
        n = d.get("count") or 0
        return n if d.get("is_count_exact", True) else max(n, MAX_RESULTS + 1)

    def hits(self, q: str, prefix: str = "") -> Iterator[dict]:
        """Natija juda ko'p bo'lsa — kod prefiksi bo'yicha bo'lib oladi (4 → 46 → 460 ...)."""
        full = f"{q} AND code:{prefix}*" if prefix else q
        n = self.count(full)
        if n == 0:
            return
        if n > MAX_RESULTS and len(prefix) < 6:
            for d in "0123456789":
                yield from self.hits(q, prefix + d)
            return
        pages = (min(n, MAX_RESULTS) + PAGE_SIZE - 1) // PAGE_SIZE
        for page in range(1, pages + 1):
            data = self.get(full, page, PAGE_SIZE)
            yield from data.get("hits") or []
            time.sleep(0.4)  # xizmatga og'irlik bermaslik


def main() -> None:
    client = Client()
    rows: Dict[str, Dict[str, object]] = {}
    seen = 0
    for country in COUNTRIES:
        q = f'countries:"en:{country}" AND states:"en:nutrition-facts-completed"'
        before = len(rows)
        for hit in client.hits(q):
            seen += 1
            row = clean(hit)
            if row and row["code"] not in rows:
                rows[row["code"]] = row
        print(f"{country}: +{len(rows) - before} (jami {len(rows)}, ko'rilgan {seen})", flush=True)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    ordered: List[Dict[str, object]] = sorted(rows.values(), key=lambda r: str(r["code"]))
    with gzip.open(OUT, "wt", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(ordered)
    print(f"Yozildi: {OUT} — {len(ordered)} ta mahsulot ({seen} tadan sifatli tanlandi)")


if __name__ == "__main__":
    main()
