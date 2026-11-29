"""Serverni uyg'oq tutish: bepul Render 15 daqiqa tashqi so'rov bo'lmasa xizmatni uxlatadi.

Uxlab qolsa: birinchi so'rov 30–60 s kutadi, fon vazifalari (21:30 hisobot, suv eslatmasi, ratsionni oldindan
tuzish) ishlamaydi. Shuning uchun server har 10 daqiqada o'zining OCHIQ manziliga (/api/health) so'rov yuboradi:
so'rov Render'ning tashqi kirishi orqali o'tadi va trafik hisoblanadi. Bitta xizmat 24/7 ishlasa oyiga ~744 soat —
bepul 750 soatga sig'adi.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

import httpx

log = logging.getLogger(__name__)


class KeepAlive:
    def __init__(self, base_url: str, interval_seconds: float = 600, client: Optional[httpx.AsyncClient] = None):
        self.url = base_url.rstrip("/") + "/api/health"
        self.interval = interval_seconds
        self.client = client
        self.ok = 0
        self.failed = 0
        self._task: Optional[asyncio.Task] = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="keepalive")
            log.info("Uyg'oq tutish yoqildi: %s har %d daqiqada", self.url, int(self.interval // 60))

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    async def ping(self) -> bool:
        client = self.client or httpx.AsyncClient()
        try:
            resp = await client.get(self.url, timeout=httpx.Timeout(30, connect=10),
                                    headers={"User-Agent": "KaloriyaAI-keepalive"})
            good = resp.status_code == 200
        except httpx.HTTPError as e:
            log.warning("Uyg'oq tutish so'rovi o'tmadi: %r", e)
            good = False
        finally:
            if self.client is None:
                await client.aclose()
        if good:
            self.ok += 1
        else:
            self.failed += 1
        return good

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.interval)
            try:
                await self.ping()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Uyg'oq tutishda xato")
