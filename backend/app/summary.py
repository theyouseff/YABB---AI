"""Kun yakuni hisoboti: har kuni kechqurun botga qisqa xabar.

Xabar 3 savolga javob beradi:
  1) Bugun qanday o'tdi? (bitta jumla — baho)
  2) Kaloriya va oqsil / yog' / uglevod me'yorga nisbatan qancha?
  3) Ertaga NIMANI o'zgartirish kerak? (bitta, eng muhim, aniq maslahat — mahalliy mahsulotlar bilan)
Hech narsa yozilmagan kun — qisqa eslatma (faqat yaqinda faol bo'lgan foydalanuvchiga).
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy import select

from .models import Meal, User
from .timeutil import day_bounds_utc, local_today, user_tz

log = logging.getLogger(__name__)

MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr",
          "noyabr", "dekabr"]

# Oqsilni to'ldirish uchun oson topiladigan mahsulotlar: (nomi, oqsil g)
PROTEIN_FOODS: List[Tuple[str, int]] = [
    ("150 g tovuq ko'kragi", 35),
    ("200 g tvorog", 34),
    ("150 g mol go'shti", 30),
    ("3 ta tuxum", 18),
    ("150 g yasmiq (pishgan)", 14),
    ("250 g qatiq", 8),
]


@dataclass
class DayTotals:
    kcal: float = 0.0
    protein: float = 0.0
    fat: float = 0.0
    carbs: float = 0.0
    count: int = 0


@dataclass
class Goals:
    kcal: int
    protein: int
    fat: int
    carbs: int
    kind: str  # lose | maintain | gain


def goals_of(user: User) -> Goals:
    kcal = user.daily_kcal_goal or 2000
    return Goals(
        kcal=kcal,
        protein=user.protein_goal or round(kcal * 0.25 / 4),
        fat=user.fat_goal or round(kcal * 0.30 / 9),
        carbs=user.carbs_goal or round(kcal * 0.45 / 4),
        kind=user.goal or "maintain",
    )


def totals_of(meals: Sequence[Meal]) -> DayTotals:
    t = DayTotals(count=len(meals))
    for m in meals:
        t.kcal += m.kcal
        t.protein += m.protein
        t.fat += m.fat
        t.carbs += m.carbs
    return t


# ---------- Baholash ----------

def kcal_state(kcal: float, g: Goals) -> str:
    """ok | over | low — maqsadga qarab (ozishda oshish yomonroq, semirishda yetmaslik)."""
    r = kcal / g.kcal if g.kcal else 1
    if g.kind == "lose":
        return "over" if r > 1.05 else "low" if r < 0.75 else "ok"
    if g.kind == "gain":
        return "low" if r < 0.92 else "over" if r > 1.20 else "ok"
    return "over" if r > 1.10 else "low" if r < 0.85 else "ok"


def macro_state(value: float, goal: int) -> str:
    if goal <= 0:
        return "ok"
    r = value / goal
    return "low" if r < 0.85 else "over" if r > 1.15 else "ok"


def is_good_day(t: DayTotals, g: Goals) -> bool:
    return t.count > 0 and kcal_state(t.kcal, g) == "ok"


def protein_fix(deficit: float) -> Tuple[str, int]:
    """Kamomadni (~80%) yopadigan eng kichik 1-2 ta mahsulot: ('150 g tovuq ko'kragi + 3 ta tuxum', 53)."""
    need = deficit * 0.8
    for name, p in reversed(PROTEIN_FOODS):  # kichigidan boshlab — bittasi yetsa, bittasi
        if p >= need:
            return name, p
    n1, p1 = PROTEIN_FOODS[0]
    for n2, p2 in reversed(PROTEIN_FOODS[1:]):
        if p1 + p2 >= need:
            return f"{n1} + {n2}", p1 + p2
    n2, p2 = PROTEIN_FOODS[1]
    return f"{n1} + {n2}", p1 + p2


def advice(t: DayTotals, g: Goals) -> str:
    """Ertaga uchun BITTA eng muhim maslahat."""
    ks = kcal_state(t.kcal, g)
    over = t.kcal - g.kcal
    if ks == "over" and g.kind != "gain":
        return (f"Kechki ovqatni yengilroq qiling: non, shirinlik va qovurilgan taomni kamaytiring — "
                f"shunda ~{fmt(over)} kkal tejaladi.")
    p_def = g.protein - t.protein
    if macro_state(t.protein, g.protein) == "low" and p_def >= 15:
        foods, grams = protein_fix(p_def)
        return f"Oqsilni to'ldiring: {foods} (+{grams} g). Oqsil to'q tutadi va mushakni saqlaydi."
    if ks == "low" and g.kind == "lose":
        return ("Juda kam yeyish metabolizmni sekinlashtiradi. Ertaga 3 mahal to'liq ovqatlaning — "
                "📋 Ratsion bo'limi tayyor menyu beradi.")
    if ks == "low":
        return "Ovqatlar orasiga gazak qo'shing: bir hovuch yong'oq, banan yoki qatiq."
    if macro_state(t.fat, g.fat) == "over":
        return "Yog' ko'p bo'ldi: osh, somsa, qovurdoq o'rniga dimlangan yoki qaynatilgan taom tanlang."
    if macro_state(t.carbs, g.carbs) == "over":
        return "Uglevod ko'p bo'ldi: non va shirinlikni kamaytirib, har mahalga sabzavot qo'shing."
    return "Shunday davom eting — natija aynan shunday kunlardan yig'iladi 💪"


def verdict(t: DayTotals, g: Goals) -> str:
    ks = kcal_state(t.kcal, g)
    pct = round(t.kcal / g.kcal * 100) if g.kcal else 0
    if ks == "over":
        return (f"⚠️ Me'yordan <b>{fmt(t.kcal - g.kcal)} kkal</b> oshdi." if g.kind != "gain"
                else "👍 Yaxshi ishtaha! Faqat me'yordan ancha oshmang.")
    if ks == "low":
        return (f"⚠️ Vazn olish uchun <b>{fmt(g.kcal - t.kcal)} kkal</b> yetmadi." if g.kind == "gain"
                else f"⚠️ Bugun juda kam yedingiz — me'yorning {pct}%.")
    macros_ok = all(macro_state(v, gl) == "ok" for v, gl in
                    ((t.protein, g.protein), (t.fat, g.fat), (t.carbs, g.carbs)))
    return "🏆 Ajoyib kun — hammasi me'yorda!" if macros_ok else "👍 Yaxshi kun — kaloriya me'yorida."


# ---------- Matn ----------

def fmt(x: float) -> str:
    return f"{int(round(abs(x))):,}".replace(",", " ")


def day_label(d: date) -> str:
    return f"{d.day}-{MONTHS[d.month - 1]}"


def _macro_line(icon: str, name: str, value: float, goal: int) -> str:
    st = macro_state(value, goal)
    diff = value - goal
    word = "kam" if diff < 0 else "ko'p"
    mark = "✅" if st == "ok" else f"⚠️ {fmt(diff)} g {word}"
    return f"{icon} {name}: <b>{fmt(value)}</b> / {goal} g  {mark}"


def summary_text(t: DayTotals, g: Goals, day: date, streak: int = 0, onboarded: bool = True) -> str:
    if t.count == 0:
        return (f"🌙 <b>Kun yakuni · {day_label(day)}</b>\n\n"
                "Bugun hech narsa yozilmadi 🤷\n"
                "Ertaga ovqatdan oldin rasmga oling — 2 soniya, qolganini o'zim hisoblayman 📷")
    pct = round(t.kcal / g.kcal * 100) if g.kcal else 0
    lines = [
        f"🌙 <b>Kun yakuni · {day_label(day)}</b>",
        verdict(t, g),
        "",
        f"🔥 Kaloriya: <b>{fmt(t.kcal)}</b> / {fmt(g.kcal)} kkal  ({pct}%)",
        _macro_line("🥩", "Oqsil", t.protein, g.protein),
        _macro_line("🧈", "Yog'", t.fat, g.fat),
        _macro_line("🍞", "Uglevod", t.carbs, g.carbs),
        "",
        f"💡 <b>Ertaga:</b> {advice(t, g)}",
    ]
    if streak >= 2:
        lines += ["", f"🔥 <b>{streak} kun</b> ketma-ket me'yorda — zanjirni uzmang!"]
    if not onboarded:
        lines += ["", "👤 <i>Me'yor taxminiy. Aniq hisob uchun ilovada anketani to'ldiring.</i>"]
    return "\n".join(lines)


# ---------- Ma'lumot yig'ish ----------

async def day_totals(session, user: User, days: int = 14) -> Dict[date, DayTotals]:
    """Oxirgi `days` kun (bugun ham) bo'yicha kunlik yig'indilar."""
    tz = user_tz(user.timezone)
    today = local_today(tz)
    start, end = day_bounds_utc(today - timedelta(days=days - 1), tz, days=days)
    q = select(Meal).where(Meal.user_id == user.id, Meal.eaten_at >= start, Meal.eaten_at < end)
    by_day: Dict[date, List[Meal]] = {}
    for m in (await session.execute(q)).scalars():
        by_day.setdefault(m.eaten_at.astimezone(tz).date(), []).append(m)
    return {d: totals_of(ms) for d, ms in by_day.items()}


def streak_of(by_day: Dict[date, DayTotals], g: Goals, today: date) -> int:
    n, d = 0, today
    while d in by_day and is_good_day(by_day[d], g):
        n += 1
        d -= timedelta(days=1)
    return n


async def build_summary(session, user: User) -> Tuple[str, DayTotals, bool]:
    """(matn, bugungi yig'indi, yaqinda faolmi)."""
    tz = user_tz(user.timezone)
    today = local_today(tz)
    by_day = await day_totals(session, user)
    t = by_day.get(today, DayTotals())
    g = goals_of(user)
    recent = any(d >= today - timedelta(days=3) for d in by_day)
    text = summary_text(t, g, today, streak_of(by_day, g, today), onboarded=user.onboarded_at is not None)
    return text, t, recent


def summary_due(user: User, now_utc: datetime, at: time) -> bool:
    tz = user_tz(user.timezone)
    now = now_utc.astimezone(tz)
    return now.time() >= at and user.last_summary_on != now.date()


# ---------- Fon vazifasi ----------

class SummaryScheduler:
    """Har 5 daqiqada: vaqti kelgan foydalanuvchilarga kun yakuni xabarini yuboradi (kuniga 1 marta)."""

    def __init__(self, sessionmaker, bot, at: time, webapp_url: str = "", interval_seconds: float = 300):
        self.sessionmaker = sessionmaker
        self.bot = bot
        self.at = at
        self.webapp_url = webapp_url
        self.interval = interval_seconds
        self._task: Optional[asyncio.Task] = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="daily-summary")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    async def _loop(self) -> None:
        await asyncio.sleep(20)
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Kun yakuni hisobotida xato")
            await asyncio.sleep(self.interval)

    async def run_once(self, now_utc: Optional[datetime] = None) -> int:
        from aiogram.exceptions import TelegramForbiddenError

        from .bot.texts import summary_keyboard

        now_utc = now_utc or datetime.now(timezone.utc)
        sent = 0
        async with self.sessionmaker() as session:
            users = (await session.execute(select(User).where(User.summary_enabled.is_(True)))).scalars().all()
            for user in users:
                if not summary_due(user, now_utc, self.at):
                    continue
                text, t, recent = await build_summary(session, user)
                user.last_summary_on = now_utc.astimezone(user_tz(user.timezone)).date()
                await session.commit()  # avval belgilaymiz — xato bo'lsa ham qayta-qayta yubormaslik uchun
                if t.count == 0 and not recent:
                    continue  # uzoq vaqt kirmagan odamni bezovta qilmaymiz
                try:
                    await self.bot.send_message(user.id, text, reply_markup=summary_keyboard(self.webapp_url))
                    sent += 1
                except TelegramForbiddenError:  # botni bloklagan
                    user.summary_enabled = False
                    await session.commit()
                except Exception:
                    log.exception("Hisobotni yuborib bo'lmadi (user %s)", user.id)
        if sent:
            log.info("Kun yakuni hisoboti yuborildi: %d ta", sent)
        return sent
