"""Kunlik kuzatuv: ichilgan suv va vazn tarixi (vazn o'zgarsa kunlik me'yor qayta hisoblanadi)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import utcnow
from .models import User, WaterLog, WeightLog
from .nutrition import Plan, calculate_plan
from .schemas import WaterOut, WeightEntry, WeightOut
from .timeutil import day_bounds_utc, local_today, user_tz

WATER_ML_PER_KG = 35
WATER_STEP_ML = 250  # bitta stakan
WATER_MIN_ML, WATER_MAX_ML, WATER_DEFAULT_ML = 1500, 4000, 2000


# ---------- Suv ----------

def water_goal_ml(weight_kg: Optional[float]) -> int:
    """Kunlik suv me'yori: 35 ml × vazn, 250 ml ga yaxlitlangan, 1.5–4 litr oralig'ida."""
    if not weight_kg:
        return WATER_DEFAULT_ML
    ml = int(round(WATER_ML_PER_KG * weight_kg / WATER_STEP_ML)) * WATER_STEP_ML
    return max(WATER_MIN_ML, min(WATER_MAX_ML, ml))


async def _water_sum(session: AsyncSession, user: User) -> int:
    tz = user_tz(user.timezone)
    start, end = day_bounds_utc(local_today(tz), tz)
    q = select(func.coalesce(func.sum(WaterLog.ml), 0)).where(
        WaterLog.user_id == user.id, WaterLog.created_at >= start, WaterLog.created_at < end
    )
    return int((await session.execute(q)).scalar_one())


async def water_today(session: AsyncSession, user: User) -> WaterOut:
    total = await _water_sum(session, user)
    return WaterOut(date=local_today(user_tz(user.timezone)), ml=max(0, total),
                    goal_ml=water_goal_ml(user.weight_kg))


async def add_water(session: AsyncSession, user: User, ml: int) -> WaterOut:
    """Suv qo'shadi; manfiy — bekor qilish. Jami 0 dan pastga tushmaydi (tuzatish yoziladi)."""
    current = max(0, await _water_sum(session, user))
    delta = max(ml, -current)
    if delta:
        session.add(WaterLog(user_id=user.id, ml=delta, created_at=utcnow()))
        await session.commit()
    return await water_today(session, user)


# ---------- Vazn ----------

async def _last_weight_log(session: AsyncSession, user_id: int) -> Optional[WeightLog]:
    q = (select(WeightLog).where(WeightLog.user_id == user_id)
         .order_by(WeightLog.created_at.desc(), WeightLog.id.desc()).limit(1))
    return (await session.execute(q)).scalar_one_or_none()


async def log_profile_weight(session: AsyncSession, user: User) -> None:
    """Anketada kiritilgan vazn tarixga yoziladi (oxirgi yozuvdan farq qilsa). Commit qilinmaydi."""
    if user.weight_kg is None:
        return
    last = await _last_weight_log(session, user.id)
    if last is None or abs(last.kg - user.weight_kg) > 1e-6:
        session.add(WeightLog(user_id=user.id, kg=user.weight_kg, created_at=utcnow()))


async def weight_history(session: AsyncSession, user: User, days: int = 90) -> WeightOut:
    """Oxirgi `days` kunlik vazn: har kun uchun shu kunning oxirgi o'lchovi, eskidan yangiga."""
    tz = user_tz(user.timezone)
    first = local_today(tz) - timedelta(days=days - 1)
    start, end = day_bounds_utc(first, tz, days=days)
    q = (select(WeightLog).where(WeightLog.user_id == user.id, WeightLog.created_at >= start,
                                 WeightLog.created_at < end)
         .order_by(WeightLog.created_at, WeightLog.id))
    by_day: Dict[date, float] = {}
    for row in (await session.execute(q)).scalars():
        by_day[row.created_at.astimezone(tz).date()] = row.kg  # keyingisi oldingisini almashtiradi
    entries: List[WeightEntry] = [WeightEntry(date=d, kg=kg) for d, kg in sorted(by_day.items())]
    return WeightOut(
        current_kg=user.weight_kg,
        start_kg=entries[0].kg if entries else user.weight_kg,
        target_kg=user.target_weight_kg,
        entries=entries,
    )


def goals_for(user: User) -> Optional[Plan]:
    """Saqlangan profil bo'yicha kunlik me'yor. Profil to'liq bo'lmasa — None.
    Maqsad vazniga yetgan (yoki o'tib ketgan) bo'lsa — "saqlash" rejimida hisoblanadi."""
    if user.onboarded_at is None or not (user.sex and user.birth_year and user.height_cm and user.weight_kg):
        return None
    goal = user.goal if user.goal in ("lose", "maintain", "gain") else "maintain"
    target = user.target_weight_kg
    if goal != "maintain" and (
        target is None
        or (goal == "lose" and user.weight_kg <= target)
        or (goal == "gain" and user.weight_kg >= target)
    ):
        goal, target = "maintain", None
    return calculate_plan(
        sex=user.sex if user.sex in ("male", "female") else "male",
        age=date.today().year - user.birth_year,
        height_cm=user.height_cm,
        weight_kg=user.weight_kg,
        activity=user.activity if user.activity in ("low", "medium", "high") else "medium",
        goal=goal,
        target_weight_kg=target,
        pace=user.pace if user.pace in ("slow", "normal", "fast") else "normal",
    )


async def save_weight(session: AsyncSession, user: User, kg: float) -> bool:
    """Vaznni yozadi va profilga qo'yadi; me'yorni qayta hisoblaydi. Kaloriya me'yori o'zgargan bo'lsa True."""
    if user.weight_kg is not None and await _last_weight_log(session, user.id) is None:
        # Tarix bo'sh (eski foydalanuvchi) — anketadagi vazn boshlang'ich nuqta bo'ladi
        session.add(WeightLog(user_id=user.id, kg=user.weight_kg, created_at=user.onboarded_at or user.created_at))
    session.add(WeightLog(user_id=user.id, kg=kg, created_at=utcnow()))
    user.weight_kg = kg
    old_kcal = user.daily_kcal_goal
    plan = goals_for(user)
    if plan is not None:
        user.daily_kcal_goal = plan.daily_kcal
        user.protein_goal = plan.protein_g
        user.fat_goal = plan.fat_g
        user.carbs_goal = plan.carbs_g
    await session.commit()
    return plan is not None and plan.daily_kcal != old_kcal


async def refresh_protein_goals(sessionmaker) -> int:
    """Bir martalik yangilash: oqsil endi semizlikda maqsad vazndan hisoblanadi. Me'yori eski formula bo'yicha
    turgan (qo'lda o'zgartirilmagan) foydalanuvchilarning oqsil/yog'/uglevodi yangilanadi. Kaloriya o'zgarmaydi."""
    from sqlalchemy import select

    from .nutrition import PROTEIN_PER_KG

    changed = 0
    async with sessionmaker() as session:
        users = (await session.execute(select(User).where(User.onboarded_at.is_not(None)))).scalars().all()
        for user in users:
            if not (user.weight_kg and user.height_cm and user.goal in PROTEIN_PER_KG):
                continue
            old_protein = round(PROTEIN_PER_KG[user.goal] * user.weight_kg)
            plan = goals_for(user)
            if plan is None or user.protein_goal != old_protein or plan.protein_g == old_protein:
                continue
            if plan.daily_kcal != user.daily_kcal_goal:  # kaloriyani qo'lda o'zgartirgan — tegmaymiz
                continue
            user.protein_goal, user.fat_goal, user.carbs_goal = plan.protein_g, plan.fat_g, plan.carbs_g
            changed += 1
        await session.commit()
    return changed
