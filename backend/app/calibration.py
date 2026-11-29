"""Shaxsiy porsiya kalibrovkasi: foydalanuvchi grammni tuzatgan sari AI taxmini unga moslashadi.

Har bir taom turi (food_db kaliti, masalan "osh") uchun: haqiqiy gramm / AI taxmini nisbati saqlanadi
(eksponensial o'rtacha). Masalan kimdir oshni doim AI taxminidan 30% ko'p yesa (katta laganda), 2 ta tuzatishdan
keyin AI taxmini avtomatik ×1.3 qilinadi. Nisbat AI ning XOM taxminiga nisbatan o'lchanadi — tuzatishlar
bir-birining ustiga ko'paytirilib ketmaydi.
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import utcnow
from .models import PortionCalibration

ALPHA = 0.35                 # yangi tuzatishning ulushi
MIN_SAMPLES = 2              # shuncha tuzatishdan keyin qo'llanadi (bitta tasodifiy tuzatish yetmaydi)
LEARN_RANGE = (0.4, 2.5)     # bitta tuzatishdan olinadigan nisbat chegarasi (xato kiritishdan himoya)
APPLY_RANGE = (0.6, 1.8)     # taxminga qo'llanadigan ko'paytiruvchi chegarasi


def _clamp(v: float, lo_hi: Tuple[float, float]) -> float:
    return max(lo_hi[0], min(lo_hi[1], v))


async def factors(session: AsyncSession, user_id: int, refs: Iterable[str]) -> Dict[str, float]:
    """Taom turlari uchun qo'llanadigan ko'paytiruvchilar (yetarli tuzatish bo'lmasa — yo'q)."""
    refs = [r for r in set(refs) if r]
    if not refs:
        return {}
    q = select(PortionCalibration).where(PortionCalibration.user_id == user_id, PortionCalibration.ref.in_(refs))
    return {c.ref: _clamp(c.ratio, APPLY_RANGE) for c in (await session.execute(q)).scalars() if c.n >= MIN_SAMPLES}


async def learn(session: AsyncSession, user_id: int, ref: Optional[str], ai_grams: Optional[float],
                grams: float) -> None:
    """Foydalanuvchi tasdiqlagan gramm bo'yicha nisbatni yangilaydi. Commit qilinmaydi."""
    if not ref or not ai_grams or ai_grams <= 0 or grams <= 0:
        return
    r = _clamp(grams / ai_grams, LEARN_RANGE)
    row = await session.get(PortionCalibration, (user_id, ref))
    if row is None:
        session.add(PortionCalibration(user_id=user_id, ref=ref, ratio=r, n=1, updated_at=utcnow()))
        return
    row.ratio = row.ratio * (1 - ALPHA) + r * ALPHA
    row.n += 1
    row.updated_at = utcnow()
