from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_images, get_session
from ..dishes import (
    add_favorite, delete_favorite, eat_dish, favorite_meal, favorite_view, find_dish, get_own_favorite,
    list_favorites, list_recipes,
)
from ..mealplan import DishOut
from ..models import User
from ..schemas import DishEatOut, FavoriteIn, MealOut

favorites_router = APIRouter(prefix="/favorites", tags=["sevimlilar"])
recipes_router = APIRouter(prefix="/recipes", tags=["retseptlar"])

NOT_FOUND = "Sevimli taom topilmadi"


async def _eat_out(session, user, pm) -> DishEatOut:
    added, day = await eat_dish(session, user, pm)
    return DishEatOut(added=[MealOut.model_validate(m) for m in added], day=day)


@favorites_router.get("", response_model=List[DishOut])
async def get_favorites(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session),
                        images=Depends(get_images)):
    return await list_favorites(session, user, images)


@favorites_router.post("", response_model=DishOut)
async def post_favorite(body: FavoriteIn, user: User = Depends(get_current_user),
                        session: AsyncSession = Depends(get_session), images=Depends(get_images)):
    try:
        fav = await add_favorite(session, user, plan_index=body.plan_index, recipe_key=body.recipe_key)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e))
    return favorite_view(fav, images)


@favorites_router.delete("/{fav_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_favorite(fav_id: int, user: User = Depends(get_current_user),
                          session: AsyncSession = Depends(get_session)):
    fav = await get_own_favorite(session, fav_id, user.id)
    if fav is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    await delete_favorite(session, fav)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@favorites_router.post("/{fav_id}/eat", response_model=DishEatOut)
async def eat_favorite(fav_id: int, user: User = Depends(get_current_user),
                       session: AsyncSession = Depends(get_session)):
    fav = await get_own_favorite(session, fav_id, user.id)
    if fav is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return await _eat_out(session, user, favorite_meal(fav))


@recipes_router.get("", response_model=List[DishOut])
async def get_recipes(
    q: str = Query(default="", max_length=100),
    limit: int = Query(default=60, ge=1, le=200),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    images=Depends(get_images),
):
    """Oxirgi 90 kun ratsionlaridagi taomlar (takrorlanmas), yangidan eskiga."""
    return await list_recipes(session, user, images, q=q, limit=limit)


@recipes_router.post("/{key}/eat", response_model=DishEatOut)
async def eat_recipe(key: str, user: User = Depends(get_current_user),
                     session: AsyncSession = Depends(get_session)):
    pm = await find_dish(session, user, key)
    if pm is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Taom topilmadi")
    return await _eat_out(session, user, pm)
