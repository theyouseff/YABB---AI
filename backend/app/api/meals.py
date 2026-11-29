from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import utcnow
from ..deps import get_current_user, get_session
from ..calibration import learn
from ..models import Meal, User
from ..schemas import MealBatchIn, MealCreate, MealOut, MealUpdate
from ..services import get_own_meal, meals_between
from ..timeutil import day_bounds_utc, local_today, user_tz

router = APIRouter(prefix="/meals", tags=["ovqatlar"])


def _clamp_time(dt: Optional[datetime]) -> datetime:
    now = utcnow()
    if dt is None:
        return now
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    # Kelajakdagi yoki juda eski vaqtni qabul qilmaymiz
    if dt > now + timedelta(minutes=5) or dt < now - timedelta(days=365):
        raise HTTPException(422, "Vaqt noto'g'ri")
    return dt


async def _get_own_meal(session: AsyncSession, meal_id: int, user: User) -> Meal:
    meal = await get_own_meal(session, meal_id, user.id)
    if meal is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ovqat topilmadi")
    return meal


@router.get("", response_model=List[MealOut])
async def list_meals(
    day: Optional[date] = Query(default=None, description="YYYY-MM-DD, standart: bugun"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    tz = user_tz(user.timezone)
    start, end = day_bounds_utc(day or local_today(tz), tz)
    return await meals_between(session, user.id, start, end)


@router.post("", response_model=MealOut, status_code=status.HTTP_201_CREATED)
async def create_meal(
    body: MealCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    meal = Meal(
        user_id=user.id,
        **body.model_dump(exclude={"eaten_at", "ref", "ai_grams"}),
        eaten_at=_clamp_time(body.eaten_at),
    )
    meal.recalc()
    session.add(meal)
    await session.commit()
    return meal


@router.post("/batch", response_model=List[MealOut], status_code=status.HTTP_201_CREATED)
async def create_meals_batch(
    body: MealBatchIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Rasmdan topilgan ovqatlar: foydalanuvchi "Qancha yedingiz?" da grammni tasdiqlagach birdaniga saqlanadi."""
    eaten_at = utcnow()
    meals = []
    for item in body.items:
        meal = Meal(user_id=user.id, **item.model_dump(exclude={"eaten_at", "ref", "ai_grams"}), eaten_at=eaten_at)
        meal.recalc()
        session.add(meal)
        meals.append(meal)
        if item.source == "ai":  # foydalanuvchi tasdiqlagan gramm — keyingi taxminlar shunga moslashadi
            await learn(session, user.id, item.ref, item.ai_grams, item.grams)
    await session.commit()
    return meals


@router.patch("/{meal_id}", response_model=MealOut)
async def update_meal(
    meal_id: int,
    body: MealUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    meal = await _get_own_meal(session, meal_id, user)
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        meal.name = data["name"]
    if "grams" in data and data["grams"] is not None:
        meal.grams = data["grams"]
    if "eaten_at" in data and data["eaten_at"] is not None:
        meal.eaten_at = _clamp_time(data["eaten_at"])
    meal.recalc()
    await session.commit()
    return meal


@router.delete("/{meal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_meal(
    meal_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    meal = await _get_own_meal(session, meal_id, user)
    await session.delete(meal)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
