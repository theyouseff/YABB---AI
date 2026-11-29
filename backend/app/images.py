"""Yuklangan rasmni xavfsiz tayyorlash (kamera, galereya, yorliq rasmlari).

Himoya:
- faqat haqiqiy rasm formatlari (fayl boshidagi "sehrli baytlar" bo'yicha, kengaytma/MIME ga ishonilmaydi);
- "rasm bombasi"dan himoya: kichik fayl, lekin ochilganda ulkan piksel o'lchami (xotirani to'ldiradi) —
  o'lcham dekodlashdan OLDIN tekshiriladi;
- animatsiyali rasmdan faqat birinchi kadr olinadi;
- barcha metama'lumotlar (EXIF: GPS joylashuv, telefon modeli, sana) o'chiriladi — rasm qayta kodlanadi;
- natija har doim toza JPEG.
"""
from __future__ import annotations

import io
import warnings
from typing import Tuple

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SIDE = 1536  # mayda detallar (dona soni, yog', qoshiq/vilka o'lchami) ko'rinsin
MAX_PIXELS = 40_000_000  # ~40 MP — zamonaviy telefon kamerasidan ham katta; undan kattasi shubhali
MAX_DIMENSION = 12_000
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "MPO", "GIF", "BMP"}

# Pillow'ning o'z himoyasi ham qattiqroq bo'lsin
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class BadImage(Exception):
    pass


def _sniff(data: bytes) -> bool:
    """Fayl boshidagi imzo — haqiqatan rasmmi (HTML, skript, arxiv va h.k. emas)."""
    head = data[:16]
    return (
        head.startswith(b"\xff\xd8\xff")                          # JPEG
        or head.startswith(b"\x89PNG\r\n\x1a\n")                  # PNG
        or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")        # WEBP
        or head[:6] in (b"GIF87a", b"GIF89a")                     # GIF
        or head.startswith(b"BM")                                 # BMP
    )


def prepare_image(data: bytes, max_side: int = MAX_SIDE) -> Tuple[bytes, str]:
    """Rasmni tekshiradi, to'g'ri aylantiradi, kichraytiradi va metama'lumotsiz JPEG qiladi."""
    if not data or not _sniff(data):
        raise BadImage("Fayl rasm emas yoki bu format qo'llab-quvvatlanmaydi (JPEG, PNG, WEBP)")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data))
            if img.format not in ALLOWED_FORMATS:
                raise BadImage("Bu rasm formati qo'llab-quvvatlanmaydi")
            w, h = img.size
            if w <= 0 or h <= 0 or w > MAX_DIMENSION or h > MAX_DIMENSION or w * h > MAX_PIXELS:
                raise BadImage("Rasm o'lchami juda katta")
            if getattr(img, "is_animated", False):
                img.seek(0)  # animatsiyadan faqat birinchi kadr
            img.load()
    except BadImage:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombWarning,
            Image.DecompressionBombError) as e:
        raise BadImage("Fayl rasm emas yoki buzilgan") from e

    img = ImageOps.exif_transpose(img)  # aylanish EXIF bo'yicha, keyin EXIF tashlab yuboriladi
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.thumbnail((max_side, max_side))

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=90, optimize=True)  # exif berilmaydi — metama'lumot saqlanmaydi
    return out.getvalue(), "image/jpeg"
