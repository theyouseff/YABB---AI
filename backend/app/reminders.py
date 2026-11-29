"""Suv ichish eslatmasi (botga): kun davomida me'yordan orqada qolsa — yumshoq eslatma.

Qoidalar:
- faqat foydalanuvchi "Eslatma"ni yoqqan bo'lsa;
- mahalliy vaqt 09:00–21:00 oralig'ida, ikki eslatma orasida kamida 2 soat;
- shu paytgacha ichilishi kerak bo'lgan miqdordan (me'yor kun bo'yi teng taqsimlanadi) 250 ml+ orqada bo'lsa;
- me'yor bajarilgan bo'lsa — yuborilmaydi.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time, timedelta, timezone
from typing import Optional

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from sqlalchemy import select

from .models import User
from .timeutil import user_tz
from .tracking import _water_sum, water_goal_ml

log = logging.getLogger(__name__)

DAY_START, DAY_END = time(9, 0), time(21, 0)
MIN_GAP = timedelta(hours=2)
BEHIND_ML = 250


def expected_ml(goal_ml: int, local: datetime) -> int:
    """Shu vaqtgacha ichilishi kerak bo'lgan miqdor (09:00 da 0, 21:00 da to'liq me'yor)."""
    start = local.replace(hour=DAY_START.hour, minute=0, second=0, microsecond=0)
    span = (DAY_END.hour - DAY_START.hour) * 3600
    share = min(1.0, max(0.0, (local - start).total_seconds() / span))
    return int(goal_ml * share)


def reminder_due(user: User, drunk_ml: int, now_utc: datetime) -> bool:
    local = now_utc.astimezone(user_tz(user.timezone))
    if not (DAY_START <= local.time() < DAY_END):
        return False
    last = user.water_reminded_at
    if last is not None and now_utc - last.astimezone(timezone.utc) < MIN_GAP:
        return False
    goal = water_goal_ml(user.weight_kg)
    return drunk_ml < goal and expected_ml(goal, local) - drunk_ml >= BEHIND_ML


def reminder_text(drunk_ml: int, goal_ml: int) -> str:
    left = max(0, goal_ml - drunk_ml)
    return (f"💧 Suv ichish vaqti!\n"
            f"Bugun: {drunk_ml / 1000:.2f} / {goal_ml / 1000:g} L — yana {left / 1000:.2f} L qoldi.\n"
            f"Hozir bir stakan (250 ml) iching.").replace(".00 ", " ")


def reminder_keyboard(webapp_url: str = "") -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="✅ +250 ml ichdim", callback_data="water_250")]]
    if webapp_url:
        rows[0].append(InlineKeyboardButton(text="💧 Suv", web_app=WebAppInfo(url=webapp_url)))
    rows.append([InlineKeyboardButton(text="🔕 Eslatmani o'chirish", callback_data="water_off")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


class WaterReminderScheduler:
    """Har 10 daqiqada eslatma kerak bo'lgan foydalanuvchilarni tekshiradi."""

    def __init__(self, sessionmaker, bot, webapp_url: str = "", interval_seconds: float = 600):
        self.sessionmaker = sessionmaker
        self.bot = bot
        self.webapp_url = webapp_url
        self.interval = interval_seconds
        self._task: Optional[asyncio.Task] = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="water-reminders")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    async def _loop(self) -> None:
        await asyncio.sleep(40)
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Suv eslatmasida xato")
            await asyncio.sleep(self.interval)

    async def run_once(self, now_utc: Optional[datetime] = None) -> int:
        from aiogram.exceptions import TelegramForbiddenError

        now_utc = now_utc or datetime.now(timezone.utc)
        sent = 0
        async with self.sessionmaker() as session:
            users = (await session.execute(select(User).where(User.water_reminder.is_(True)))).scalars().all()
            for user in users:
                local_day = now_utc.astimezone(user_tz(user.timezone)).date()
                drunk = max(0, await _water_sum(session, user, local_day))
                if not reminder_due(user, drunk, now_utc):
                    continue
                user.water_reminded_at = now_utc
                await session.commit()  # avval belgilaymiz — xato bo'lsa ham qayta-qayta yubormaslik uchun
                try:
                    await self.bot.send_message(user.id, reminder_text(drunk, water_goal_ml(user.weight_kg)),
                                                reply_markup=reminder_keyboard(self.webapp_url))
                    sent += 1
                except TelegramForbiddenError:  # botni bloklagan
                    user.water_reminder = False
                    await session.commit()
                except Exception:
                    log.exception("Suv eslatmasini yuborib bo'lmadi (user %s)", user.id)
        if sent:
            log.info("Suv eslatmasi yuborildi: %d ta", sent)
        return sent
