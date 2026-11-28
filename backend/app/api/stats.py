from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_session
from ..models import User
from ..services import meals_between, totals_of
from ..schemas import DayOut, MealOut, Totals, WeekDay, WeekOut
from ..timeutil import day_bounds_utc, local_today, user_tz

router = APIRouter(prefix="/stats", tags=["statistika"])


@router.get("/day", response_model=DayOut)
async def day_stats(
    day: Optional[date] = Query(default=None, description="YYYY-MM-DD, standart: bugun"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    tz = user_tz(user.timezone)
    d = day or local_today(tz)
    start, end = day_bounds_utc(d, tz)
    meals = await meals_between(session, user.id, start, end)
    return DayOut(
        date=d,
        totals=totals_of(meals),
        goal_kcal=user.daily_kcal_goal,
        meals=[MealOut.model_validate(m) for m in meals],
    )


@router.get("/week", response_model=WeekOut)
async def week_stats(
    end: Optional[date] = Query(default=None, description="Oxirgi kun, standart: bugun"),
    days: int = Query(default=7, ge=1, le=31),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    tz = user_tz(user.timezone)
    last = end or local_today(tz)
    first = last - timedelta(days=days - 1)
    start, stop = day_bounds_utc(first, tz, days=days)
    meals = await meals_between(session, user.id, start, stop)

    buckets: Dict[date, list] = {first + timedelta(days=i): [] for i in range(days)}
    for m in meals:
        buckets.setdefault(m.eaten_at.astimezone(tz).date(), []).append(m)

    out = [WeekDay(date=d, totals=totals_of(ms), meals_count=len(ms)) for d, ms in sorted(buckets.items())]
    logged = [d.totals.kcal for d in out if d.meals_count]
    return WeekOut(
        goal_kcal=user.daily_kcal_goal,
        days=out,
        average_kcal=round(sum(logged) / len(logged), 1) if logged else 0,
    )
