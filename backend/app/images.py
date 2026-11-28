from __future__ import annotations

import io
from typing import Tuple

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SIDE = 1536  # mayda detallar (dona soni, yog', qoshiq/vilka o'lchami) ko'rinsin


class BadImage(Exception):
    pass


def prepare_image(data: bytes, max_side: int = MAX_SIDE) -> Tuple[bytes, str]:
    """Rasmni to'g'ri aylantiradi, kichraytiradi va JPEG qiladi (AI tokenlarini tejaydi)."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError) as e:
        raise BadImage("Fayl rasm emas yoki buzilgan") from e

    img = ImageOps.exif_transpose(img)
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.thumbnail((max_side, max_side))

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=90, optimize=True)
    return out.getvalue(), "image/jpeg"
