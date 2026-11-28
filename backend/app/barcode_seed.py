"""Tayyor shtrix kod bazasini (data/barcodes_off.csv.gz) serverdagi bazaga yuklash.

Fayl scripts/build_barcode_seed.py bilan Open Food Facts'dan yig'iladi (faqat sifatli yozuvlar).
Server ishga tushganda fonda bir marta yuklanadi; fayl o'zgarsa (yangi versiya) — qayta yuklanadi.
Qoidalar:
- yangi kod — qo'shiladi;
- AI topgan / taxmin qilgan / topilmagan ("web", "guess", "miss") — Open Food Facts qiymati bilan almashtiriladi;
- foydalanuvchi yorlig'idan o'qilgan ("label") — tegilmaydi (aynan o'sha qadoq).
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import logging
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .db import utcnow
from .models import AppMeta, BarcodeProduct

log = logging.getLogger(__name__)

SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "barcodes_off.csv.gz"
META_KEY = "barcode_seed_sha"
BATCH = 1000
REPLACEABLE = ("miss", "web", "guess", "off")


def _num(v: str) -> Optional[float]:
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


def read_rows(raw: bytes) -> List[Dict[str, object]]:
    rows = []
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append({
                "code": r["code"], "source": "off", "name": r["name"][:200], "brand": (r.get("brand") or None),
                "kcal_100g": float(r["kcal_100g"]), "protein_100g": float(r["protein_100g"]),
                "fat_100g": float(r["fat_100g"]), "carbs_100g": float(r["carbs_100g"]),
                "package_g": _num(r.get("package_g", "")), "serving_g": _num(r.get("serving_g", "")),
            })
    return rows


async def _upsert(session: AsyncSession, rows: Iterable[Dict[str, object]]) -> None:
    dialect = session.bind.dialect.name
    insert = postgresql.insert if dialect == "postgresql" else sqlite.insert
    now = utcnow()
    batch = [{**r, "updated_at": now} for r in rows]
    stmt = insert(BarcodeProduct).values(batch)
    cols = ("source", "name", "brand", "kcal_100g", "protein_100g", "fat_100g", "carbs_100g",
            "package_g", "serving_g", "updated_at")
    stmt = stmt.on_conflict_do_update(
        index_elements=[BarcodeProduct.code],
        set_={c: getattr(stmt.excluded, c) for c in cols},
        where=BarcodeProduct.source.in_(REPLACEABLE),
    )
    await session.execute(stmt)


async def load_seed(sessionmaker: async_sessionmaker, path: Path = SEED_PATH, force: bool = False) -> int:
    """Faylni bazaga yuklaydi. Allaqachon shu versiya yuklangan bo'lsa — 0."""
    if not path.exists():
        return 0
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    async with sessionmaker() as session:
        meta = await session.get(AppMeta, META_KEY)
        if meta is not None and meta.value == sha and not force:
            return 0
        rows = read_rows(raw)
        for i in range(0, len(rows), BATCH):
            await _upsert(session, rows[i:i + BATCH])
            await session.commit()
        if meta is None:
            session.add(AppMeta(key=META_KEY, value=sha))
        else:
            meta.value = sha
        await session.commit()
    log.info("Shtrix kod bazasi yuklandi: %d ta mahsulot (Open Food Facts)", len(rows))
    return len(rows)


async def count_products(session: AsyncSession) -> int:
    from sqlalchemy import func
    return (await session.execute(select(func.count()).select_from(BarcodeProduct)
                                  .where(BarcodeProduct.source != "miss"))).scalar_one()
