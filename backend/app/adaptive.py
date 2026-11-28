"""Moslashuvchan TDEE: kunlik sarfni formuladan emas, foydalanuvchining HAQIQIY natijasidan hisoblash.

G'oya (energiya balansi): oxirgi 2-4 hafta o'rtacha yeyilgan kaloriya va shu vaqtdagi vazn o'zgarishi
ma'lum bo'lsa, haqiqiy sarf = o'rtacha yeyilgan kkal − (vazn o'zgarishi kg/kun × 7700).
Masalan kuniga 2000 kkal yeb, haftasiga 0.5 kg ozgan odamning sarfi ≈ 2000 + 0.5×7700/7 ≈ 2550 kkal.

Ehtiyot choralari:
- Vazn kundan-kunga suv hisobiga ±1 kg o'ynaydi — shuning uchun ikki nuqta emas, barcha o'lchovlar bo'yicha
  chiziqli trend (regressiya) olinadi va kamida 14 kunlik oraliq, 3+ o'lchov talab qilinadi.
- Ovqat hamma kunlarda ham yozilmaydi — faqat "to'liq yozilgan" kunlar (me'yorning yarmidan ko'pi) olinadi,
  bunday kunlar kamida 10 ta bo'lishi kerak.
- Natija formula bilan aralashtiriladi (ma'lumot qancha ko'p va uzoq bo'lsa, haqiqiy natija ulushi shuncha
  katta: 30% → 80%) va formuladan ±25% dan uzoqlashmaydi.
Bu yondashuv MacroFactor / NIH Body Weight Planner kabi ilovalarda ishlatiladigan usulning soddalashtirilgani.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Meal, User, WeightLog
from .nutrition import KCAL_PER_KG
from .timeutil import day_bounds_utc, local_today, user_tz

WINDOW_DAYS = 28        # qancha orqaga qaraladi
MIN_SPAN_DAYS = 14      # birinchi va oxirgi vazn o'lchovi orasida kamida shuncha kun
MIN_WEIGHINS = 3        # kamida shuncha vazn o'lchovi (turli kunlarda)
MIN_LOGGED_DAYS = 10    # kamida shuncha "to'liq yozilgan" kun
FULL_DAY_SHARE = 0.5    # kun "to'liq yozilgan" hisoblanadi: yeyilgan ≥ me'yorning 50%
FULL_DAY_MIN_KCAL = 800
MAX_DEVIATION = 0.25    # haqiqiy sarf formuladan ko'pi bilan ±25%
WEIGHT_MIN, WEIGHT_MAX = 0.3, 0.8  # haqiqiy natijaning ulushi (ma'lumot sifatiga qarab)
FULL_QUALITY_DAYS = 21  # shuncha kun yozilgan va shuncha kunlik oraliqda ulush maksimal bo'ladi


@dataclass
class Observation:
    """Oxirgi 4 hafta ma'lumotidan hisoblangan natija (yetarli bo'lmasa ham — nimasi yetmasligi bilan)."""

    logged_days: int
    weighins: int
    span_days: int
    avg_intake: Optional[float]      # to'liq yozilgan kunlardagi o'rtacha kkal
    kg_per_week: Optional[float]     # vazn trendi (manfiy — ozish)
    observed_tdee: Optional[float]   # haqiqiy sarf (formuladan ±25% bilan cheklanmagan)
    weight: float                    # formula bilan aralashtirishdagi ulush (0 — yetarli emas)

    @property
    def ready(self) -> bool:
        return self.observed_tdee is not None


def _slope_per_day(points: List[Tuple[int, float]]) -> float:
    """Eng kichik kvadratlar bo'yicha chiziq qiyaligi (kg/kun)."""
    n = len(points)
    mx = sum(x for x, _ in points) / n
    my = sum(y for _, y in points) / n
    den = sum((x - mx) ** 2 for x, _ in points)
    if den == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in points) / den


def observe(daily_kcal: Dict[date, float], weights: Dict[date, float], goal_kcal: float) -> Observation:
    """Sof hisob (bazasiz): kunlik yeyilgan kkal va kunlik vazn (kunning oxirgi o'lchovi)."""
    threshold = max(FULL_DAY_MIN_KCAL, goal_kcal * FULL_DAY_SHARE)
    full = [k for k in daily_kcal.values() if k >= threshold]
    days = sorted(weights)
    span = (days[-1] - days[0]).days if days else 0
    obs = Observation(logged_days=len(full), weighins=len(days), span_days=span,
                      avg_intake=sum(full) / len(full) if full else None,
                      kg_per_week=None, observed_tdee=None, weight=0.0)
    if len(days) >= 2:
        slope = _slope_per_day([((d - days[0]).days, weights[d]) for d in days])
        obs.kg_per_week = round(slope * 7, 2)
    if len(full) < MIN_LOGGED_DAYS or len(days) < MIN_WEIGHINS or span < MIN_SPAN_DAYS:
        return obs
    obs.observed_tdee = obs.avg_intake - (obs.kg_per_week / 7) * KCAL_PER_KG
    quality = min(1.0, len(full) / FULL_QUALITY_DAYS) * min(1.0, span / FULL_QUALITY_DAYS)
    obs.weight = round(WEIGHT_MIN + (WEIGHT_MAX - WEIGHT_MIN) * quality, 2)
    return obs


def blend(formula_tdee: float, observed_tdee: Optional[float], weight: float) -> float:
    """Formula va haqiqiy sarfni aralashtiradi; haqiqiy qiymat formuladan ±25% bilan cheklanadi."""
    if observed_tdee is None or weight <= 0:
        return formula_tdee
    lo, hi = formula_tdee * (1 - MAX_DEVIATION), formula_tdee * (1 + MAX_DEVIATION)
    clamped = max(lo, min(hi, observed_tdee))
    return formula_tdee * (1 - weight) + clamped * weight


async def collect(session: AsyncSession, user: User, today: Optional[date] = None) -> Observation:
    """Oxirgi 28 kun (bugunsiz — bugun hali tugamagan) ovqat va vazn ma'lumotini yig'adi."""
    tz = user_tz(user.timezone)
    today = today or local_today(tz)
    first = today - timedelta(days=WINDOW_DAYS)
    start, end = day_bounds_utc(first, tz, days=WINDOW_DAYS)  # [first, today)

    daily: Dict[date, float] = {}
    q = select(Meal.eaten_at, Meal.kcal).where(Meal.user_id == user.id, Meal.eaten_at >= start, Meal.eaten_at < end)
    for eaten_at, kcal in (await session.execute(q)).all():
        d = eaten_at.astimezone(tz).date()
        daily[d] = daily.get(d, 0.0) + (kcal or 0.0)

    # Vazn: bugungi o'lchov ham olinadi (ertalab tortilgan bo'lishi mumkin)
    w_start, w_end = day_bounds_utc(first, tz, days=WINDOW_DAYS + 1)
    weights: Dict[date, float] = {}
    q = (select(WeightLog.created_at, WeightLog.kg)
         .where(WeightLog.user_id == user.id, WeightLog.created_at >= w_start, WeightLog.created_at < w_end)
         .order_by(WeightLog.created_at, WeightLog.id))
    for created_at, kg in (await session.execute(q)).all():
        weights[created_at.astimezone(tz).date()] = kg
    return observe(daily, weights, user.daily_kcal_goal or 2000)


async def refresh(session: AsyncSession, user: User, force: bool = False) -> bool:
    """Kuniga bir marta (yoki force) haqiqiy sarfni qayta hisoblab profilga yozadi. Commit qilinmaydi.
    Kunlik me'yor o'zgargan bo'lsa True (keyin goals qayta hisoblanadi)."""
    today = local_today(user_tz(user.timezone))
    if not force and user.adaptive_updated_on == today:
        return False
    obs = await collect(session, user, today)
    old = (user.adaptive_tdee, user.adaptive_weight)
    if obs.ready:
        user.adaptive_tdee = int(round(obs.observed_tdee))
        user.adaptive_weight = obs.weight
    else:
        # Ma'lumot yetmay qoldi (masalan 2 hafta ovqat yozilmadi) — eski natija ishlatilmaydi
        user.adaptive_tdee, user.adaptive_weight = None, None
    user.adaptive_updated_on = today
    return (user.adaptive_tdee, user.adaptive_weight) != old
