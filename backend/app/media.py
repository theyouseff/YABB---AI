"""Rasmlarni tayyorlash: foydalanuvchi yuklagan ovqat rasmlari va ratsion taomlari rasmlari.

Saqlash — storage.MediaStore (disk yoki baza). Rasmlar /media/... manzilida tarqatiladi.
Nomlari tasodifiy (uuid) yoki taom tavsifidan olingan xesh.
"""
from __future__ import annotations

import hashlib
import io
import re
import uuid
from typing import Optional

from PIL import Image, ImageOps

MEALS_SUBDIR = "meals"
DISHES_SUBDIR = "dishes"
THUMB_SIZE = (560, 560)
DISH_SIZE = (900, 600)  # 3:2 to'rtburchak


def media_url(rel: Optional[str]) -> Optional[str]:
    return f"/media/{rel}" if rel else None


def new_meal_rel() -> str:
    return f"{MEALS_SUBDIR}/{uuid.uuid4().hex}.jpg"


def meal_photo_bytes(jpeg_bytes: bytes) -> bytes:
    """Yuklangan ovqat rasmini kichraytiradi (bazada ham kam joy egallasin)."""
    img = Image.open(io.BytesIO(jpeg_bytes))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail(THUMB_SIZE)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78, optimize=True)
    return buf.getvalue()


_norm_re = re.compile(r"[^a-z0-9]+")


def dish_key(text: str) -> str:
    """Bir xil taom (tavsifi) uchun bir xil fayl nomi — rasm qayta yaratilmaydi."""
    norm = _norm_re.sub(" ", text.lower()).strip()
    return hashlib.sha1(norm.encode()).hexdigest()[:20]


def dish_rel(text: str) -> str:
    return f"{DISHES_SUBDIR}/{dish_key(text)}.jpg"


def dish_image_bytes(raw: bytes, crop_bottom: float = 0.0) -> bytes:
    """Rasmni 3:2 to'rtburchakka kesadi. crop_bottom — pastdagi logotipni kesish ulushi."""
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    if crop_bottom:
        w, h = img.size
        img = img.crop((0, 0, w, int(h * (1 - crop_bottom))))
    img = ImageOps.fit(img, DISH_SIZE, method=Image.Resampling.LANCZOS, centering=(0.5, 0.45))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80, optimize=True)
    return buf.getvalue()
