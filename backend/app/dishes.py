"""Sevimli taomlar va retseptlar (foydalanuvchi ratsionlari tarixidagi taomlar)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .dish_images import DishImageWorker
from .mealplan import DayMenu, DishOut, PlanMeal, dish_out
from .models import FavoriteDish, Meal, MealPlan, User
from .schemas import DayOut, MealOut
from .services import (
    dish_image_credit, dish_image_url, enqueue_dish_image, favorite_ids, log_dish, meals_between, totals_of,
)
from .timeutil import day_bounds_utc, local_today, user_tz

RECIPES_DAYS = 90


def _view(m: PlanMeal, images: Optional[DishImageWorker], favorite_id: Optional[int] = None,
          last_date: Optional[date] = None) -> DishOut:
    enqueue_dish_image(m, images)
    return dish_out(m, dish_image_url(m, images), dish_image_credit(m, images), favorite_id, last_date)


def _matches(m: PlanMeal, q: str) -> bool:
    q = q.casefold()
    return q in m.title.casefold() or any(q in i.name.casefold() for i in m.items)


# ---------- Retseptlar (ratsion tarixi) ----------

async def _history(session: AsyncSession, user: User) -> List[Tuple[date, PlanMeal]]:
    """Oxirgi 90 kun ratsionlaridagi takrorlanmas taomlar (key bo'yicha), yangidan eskiga."""
    today = local_today(user_tz(user.timezone))
    q = (select(MealPlan.day, MealPlan.menu_json)
         .where(MealPlan.user_id == user.id, MealPlan.day <= today,
                MealPlan.day > today - timedelta(days=RECIPES_DAYS))
         .order_by(MealPlan.day.desc()))
    seen: Dict[str, Tuple[date, PlanMeal]] = {}
    for day, raw in (await session.execute(q)).all():
        try:
            menu = DayMenu.model_validate_json(raw)
        except ValueError:
            continue
        for m in menu.meals:
            seen.setdefault(m.key, (day, m))
    return list(seen.values())


async def list_recipes(session: AsyncSession, user: User, images: Optional[DishImageWorker] = None,
                       q: str = "", limit: int = 60) -> List[DishOut]:
    favs = await favorite_ids(session, user.id)
    q = q.strip()
    found = [(d, m) for d, m in await _history(session, user) if not q or _matches(m, q)]
    return [_view(m, images, favs.get(m.key), d) for d, m in found[:limit]]


async def find_dish(session: AsyncSession, user: User, key: str) -> Optional[PlanMeal]:
    """Taomni kaliti bo'yicha topadi: avval ratsion tarixidan, keyin sevimlilardan."""
    for _, m in await _history(session, user):
        if m.key == key:
            return m
    fav = await _favorite_by_key(session, user.id, key)
    return favorite_meal(fav) if fav is not None else None


# ---------- Sevimlilar ----------

async def _favorite_by_key(session: AsyncSession, user_id: int, key: str) -> Optional[FavoriteDish]:
    q = select(FavoriteDish).where(FavoriteDish.user_id == user_id, FavoriteDish.key == key)
    return (await session.execute(q)).scalar_one_or_none()


async def get_own_favorite(session: AsyncSession, fav_id: int, user_id: int) -> Optional[FavoriteDish]:
    fav = await session.get(FavoriteDish, fav_id)
    if fav is None or fav.user_id != user_id:
        return None
    return fav


def favorite_meal(fav: FavoriteDish) -> PlanMeal:
    return PlanMeal.model_validate_json(fav.meal_json)


def favorite_view(fav: FavoriteDish, images: Optional[DishImageWorker] = None) -> DishOut:
    return _view(favorite_meal(fav), images, fav.id)


async def list_favorites(session: AsyncSession, user: User,
                         images: Optional[DishImageWorker] = None) -> List[DishOut]:
    q = (select(FavoriteDish).where(FavoriteDish.user_id == user.id)
         .order_by(FavoriteDish.created_at.desc(), FavoriteDish.id.desc()))
    return [favorite_view(f, images) for f in (await session.execute(q)).scalars()]


async def _today_plan_meal(session: AsyncSession, user: User, index: int) -> PlanMeal:
    q = select(MealPlan).where(MealPlan.user_id == user.id, MealPlan.day == local_today(user_tz(user.timezone)))
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        raise LookupError("Bugungi ratsion topilmadi")
    menu = DayMenu.model_validate_json(row.menu_json)
    if not 0 <= index < len(menu.meals):
        raise LookupError("Bunday ovqat yo'q")
    return menu.meals[index]


async def add_favorite(session: AsyncSession, user: User, plan_index: Optional[int] = None,
                       recipe_key: Optional[str] = None) -> FavoriteDish:
    """Taomni sevimlilarga qo'shadi. Allaqachon bor bo'lsa — o'shani qaytaradi. Topilmasa LookupError."""
    if plan_index is not None:
        pm = await _today_plan_meal(session, user, plan_index)
    else:
        pm = await find_dish(session, user, recipe_key or "")
        if pm is None:
            raise LookupError("Taom topilmadi")
    existing = await _favorite_by_key(session, user.id, pm.key)
    if existing is not None:
        return existing
    fav = FavoriteDish(user_id=user.id, key=pm.key, title=pm.title[:200], meal_json=pm.model_dump_json())
    session.add(fav)
    try:
        await session.commit()
    except IntegrityError:  # bir vaqtda ikki marta bosilgan
        await session.rollback()
        fav = await _favorite_by_key(session, user.id, pm.key)
        assert fav is not None
    return fav


async def delete_favorite(session: AsyncSession, fav: FavoriteDish) -> None:
    await session.delete(fav)
    await session.commit()


# ---------- "Yedim" ----------

async def _today_view(session: AsyncSession, user: User) -> DayOut:
    tz = user_tz(user.timezone)
    d = local_today(tz)
    start, end = day_bounds_utc(d, tz)
    meals = await meals_between(session, user.id, start, end)
    return DayOut(date=d, totals=totals_of(meals), goal_kcal=user.daily_kcal_goal,
                  meals=[MealOut.model_validate(m) for m in meals])


async def eat_dish(session: AsyncSession, user: User, pm: PlanMeal) -> Tuple[List[Meal], DayOut]:
    """Taom bugungi ro'yxatga ratsiondagi "Yedim" kabi bitta yozuv bo'lib qo'shiladi."""
    meal = log_dish(session, user, pm)
    await session.commit()
    return [meal], await _today_view(session, user)


__all__ = [
    "add_favorite", "delete_favorite", "eat_dish", "favorite_meal", "favorite_view", "find_dish",
    "get_own_favorite", "list_favorites", "list_recipes",
]
