"""Rasmlarni diskda saqlash: foydalanuvchi yuklagan ovqat rasmlari va ratsion taomlari rasmlari.

Fayllar /media/... manzilida tarqatiladi. Nomlari tasodifiy (uuid) yoki taom tavsifidan olingan xesh.
"""
from __future__ import annotations

import hashlib
import io
import re
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps

MEALS_SUBDIR = "meals"
DISHES_SUBDIR = "dishes"
THUMB_SIZE = (640, 640)
DISH_SIZE = (900, 600)  # 3:2 to'rtburchak


def media_url(rel: Optional[str]) -> Optional[str]:
    return f"/media/{rel}" if rel else None


def save_meal_photo(media_root: Path, jpeg_bytes: bytes) -> str:
    """Yuklangan ovqat rasmini kichraytirib saqlaydi va nisbiy yo'lini qaytaradi."""
    img = Image.open(io.BytesIO(jpeg_bytes))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail(THUMB_SIZE)
    rel = f"{MEALS_SUBDIR}/{uuid.uuid4().hex}.jpg"
    path = media_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="JPEG", quality=82, optimize=True)
    return rel


_norm_re = re.compile(r"[^a-z0-9]+")


def dish_key(text: str) -> str:
    """Bir xil taom (tavsifi) uchun bir xil fayl nomi — rasm qayta yaratilmaydi."""
    norm = _norm_re.sub(" ", text.lower()).strip()
    return hashlib.sha1(norm.encode()).hexdigest()[:20]


def dish_rel(text: str) -> str:
    return f"{DISHES_SUBDIR}/{dish_key(text)}.jpg"


def save_dish_image(media_root: Path, rel: str, raw: bytes, crop_bottom: float = 0.0) -> None:
    """Rasmni 3:2 to'rtburchakka kesib saqlaydi. crop_bottom — pastdagi logotipni kesish ulushi."""
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    if crop_bottom:
        w, h = img.size
        img = img.crop((0, 0, w, int(h * (1 - crop_bottom))))
    img = ImageOps.fit(img, DISH_SIZE, method=Image.Resampling.LANCZOS, centering=(0.5, 0.45))
    path = media_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    img.save(tmp, format="JPEG", quality=84, optimize=True)
    tmp.replace(path)  # yarim yozilgan fayl ko'rinmasin
