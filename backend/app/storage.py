"""Rasmlar ombori: diskda (lokal / VPS) yoki bazada (Render kabi vaqtinchalik diskli hosting).

Kodning qolgan qismi rasm qayerda turganini bilmaydi: put / read / exists / meta.
Ratsion taomlari rasmlari ro'yxati (va muallif ma'lumoti) xotirada ham saqlanadi — sahifa
tez ochilishi uchun har safar bazaga murojaat qilinmaydi.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path
from typing import Dict, Optional

from sqlalchemy import select

log = logging.getLogger(__name__)

# Faqat shu ko'rinishdagi yo'llar qabul qilinadi (yo'l orqali boshqa fayllarga chiqib bo'lmasin)
SAFE_REL = re.compile(r"^(meals|dishes)/[A-Za-z0-9_-]{1,64}\.jpg$")


class MediaStore:
    def __init__(self, root: Optional[Path] = None, sessionmaker=None, use_db: bool = False):
        self.root = root
        self.sessionmaker = sessionmaker
        self.use_db = use_db and sessionmaker is not None
        self._index: Dict[str, Dict[str, str]] = {}  # bazadagi taom rasmlari: rel → muallif ma'lumoti

    @staticmethod
    def valid(rel: str) -> bool:
        return bool(SAFE_REL.match(rel or ""))

    async def start(self) -> None:
        """Bazadagi taom rasmlari ro'yxatini xotiraga yuklaydi."""
        if not self.use_db:
            if self.root:
                self.root.mkdir(parents=True, exist_ok=True)
            return
        from .models import MediaFile

        try:
            async with self.sessionmaker() as s:
                rows = await s.execute(select(MediaFile.key, MediaFile.meta).where(MediaFile.key.like("dishes/%")))
                for key, meta in rows.all():
                    self._index[key] = _loads(meta)
        except Exception as e:  # jadval hali yo'q (migratsiyadan oldin) — bo'sh ro'yxat bilan davom etamiz
            log.warning("Taom rasmlari ro'yxatini yuklab bo'lmadi: %r", e)
            return
        log.info("Bazadan %d ta taom rasmi topildi", len(self._index))

    # ---------- O'qish ----------
    def exists(self, rel: str) -> bool:
        if self.use_db:
            return rel in self._index
        return self.root is not None and (self.root / rel).exists()

    def meta(self, rel: str) -> Optional[Dict[str, str]]:
        if self.use_db:
            return self._index.get(rel) or None
        try:
            return json.loads((self.root / rel).with_suffix(".json").read_text())
        except (OSError, ValueError, TypeError):
            return None

    async def read(self, rel: str) -> Optional[bytes]:
        if not self.valid(rel):
            return None
        if self.use_db:
            from .models import MediaFile

            async with self.sessionmaker() as s:
                row = await s.get(MediaFile, rel)
                return row.content if row else None
        try:
            return await asyncio.to_thread((self.root / rel).read_bytes)
        except OSError:
            return None

    # ---------- Yozish ----------
    async def put(self, rel: str, data: bytes, meta: Optional[Dict[str, str]] = None) -> None:
        if not self.valid(rel):
            raise ValueError(f"noto'g'ri rasm yo'li: {rel}")
        if self.use_db:
            from .models import MediaFile

            async with self.sessionmaker() as s:
                await s.merge(MediaFile(key=rel, content=data, content_type="image/jpeg",
                                        meta=json.dumps(meta, ensure_ascii=False) if meta else None))
                await s.commit()
            if rel.startswith("dishes/"):
                self._index[rel] = meta or {}
            return
        await asyncio.to_thread(self._write_disk, rel, data, meta)

    def _write_disk(self, rel: str, data: bytes, meta: Optional[Dict[str, str]]) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)  # yarim yozilgan fayl ko'rinmasin
        if meta is not None:
            path.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False))


def _loads(raw: Optional[str]) -> Dict[str, str]:
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}
