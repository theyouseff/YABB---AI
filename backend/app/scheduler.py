"""Fon vazifalari: har bir foydalanuvchi uchun bugungi ratsionni oldindan tuzib qo'yish.

Shunda foydalanuvchi "Ratsion" bo'limiga kirganda kutmaydi — ratsion va rasmlar tayyor turadi.
Har 15 daqiqada tekshiradi: yarim tundan keyin yangi kun boshlanganda ratsion o'zi tuziladi.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional, Set

from sqlalchemy import select

from .ai import FoodRecognizerChain
from .dish_images import DishImageWorker
from .models import User
from .services import ensure_next_variant, ensure_today_plan, reset_today_plan_if_untouched
from .tracking import refresh_goals

log = logging.getLogger(__name__)


class PlanScheduler:
    def __init__(self, sessionmaker, chain: FoodRecognizerChain, images: Optional[DishImageWorker],
                 interval_seconds: float = 15 * 60):
        self.sessionmaker = sessionmaker
        self.chain = chain
        self.images = images
        self.interval = interval_seconds
        self.inflight: Set[int] = set()
        self.tasks: Set[asyncio.Task] = set()
        self._loop_task: Optional[asyncio.Task] = None

    def schedule(self, user_id: int) -> None:
        """Bitta foydalanuvchi uchun fonda tuzish (masalan anketa saqlangandan keyin darhol)."""
        if user_id in self.inflight:
            return
        self.inflight.add(user_id)
        task = asyncio.create_task(self._ensure(user_id))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _ensure(self, user_id: int) -> None:
        try:
            await self._refresh_goals(user_id)
            await ensure_today_plan(self.sessionmaker, self.chain, user_id, self.images)
            await ensure_next_variant(self.sessionmaker, self.chain, user_id, self.images)
        finally:
            self.inflight.discard(user_id)

    async def _refresh_goals(self, user_id: int) -> None:
        """Kuniga bir marta moslashuvchan TDEE: me'yor o'zgarsa bugungi (yeyilmagan) ratsion yangidan tuziladi."""
        try:
            async with self.sessionmaker() as session:
                user = await session.get(User, user_id)
                if user is not None and await refresh_goals(session, user):
                    log.info("Moslashuvchan TDEE: user %s me'yori %s kkal", user_id, user.daily_kcal_goal)
                    await reset_today_plan_if_untouched(session, user)
        except Exception:
            log.exception("Moslashuvchan TDEE hisoblanmadi (user %s)", user_id)

    async def run_once(self) -> None:
        async with self.sessionmaker() as session:
            ids = list((await session.execute(select(User.id).where(User.onboarded_at.is_not(None)))).scalars())
        for uid in ids:  # ketma-ket — bepul AI limitlarini birdaniga sarflamaslik uchun
            if uid in self.inflight:
                continue
            self.inflight.add(uid)
            await self._ensure(uid)

    def start(self) -> None:
        if self._loop_task is None:
            self._loop_task = asyncio.create_task(self._loop(), name="plan-scheduler")

    async def _loop(self) -> None:
        await asyncio.sleep(5)
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Ratsion rejalashtiruvchisida xato")
            await asyncio.sleep(self.interval)

    async def stop(self) -> None:
        for t in [self._loop_task, *self.tasks]:
            if t:
                t.cancel()
        for t in [self._loop_task, *self.tasks]:
            if t:
                try:
                    await t
                except (asyncio.CancelledError, Exception):
                    pass
