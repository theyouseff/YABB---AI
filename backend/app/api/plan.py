from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import FoodRecognizerChain
from ..deps import get_chain, get_current_user, get_images, get_session
from ..mealplan import PlanOut
from ..models import User
from ..schemas import MealOut
from ..services import AIUnavailable, NotOnboarded, NoVariantsLeft, eat_plan_meal, get_today_plan

router = APIRouter(prefix="/plan", tags=["ratsion"])


class EatOut(BaseModel):
    plan: PlanOut
    added: List[MealOut]


class ProductsIn(BaseModel):
    products: str = Field(min_length=3, max_length=500)


async def _plan(session, chain, user, regenerate: bool, images, products: str = "") -> PlanOut:
    try:
        return await get_today_plan(session, chain, user, regenerate=regenerate, images=images, products=products)
    except NotOnboarded as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    except NoVariantsLeft as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(e))
    except AIUnavailable as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))


@router.get("/today", response_model=PlanOut)
async def today_plan(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_chain),
    images=Depends(get_images),
):
    """Bugungi ratsion. Odatda fonda oldindan tuzilgan bo'ladi; bo'lmasa shu yerda tuziladi."""
    return await _plan(session, chain, user, regenerate=False, images=images)


@router.post("/today/regenerate", response_model=PlanOut)
async def regenerate_plan(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_chain),
    images=Depends(get_images),
):
    return await _plan(session, chain, user, regenerate=True, images=images)


@router.post("/today/from-products", response_model=PlanOut)
async def plan_from_products(
    body: ProductsIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_chain),
    images=Depends(get_images),
):
    """"O'zimdagi mahsulotlardan ratsion": AI faqat foydalanuvchi yozgan mahsulotlardan tuzadi."""
    if not body.products.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Mahsulotlarni yozing")
    return await _plan(session, chain, user, regenerate=True, images=images, products=body.products)


@router.post("/today/meals/{index}/eat", response_model=EatOut)
async def eat_meal(
    index: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    images=Depends(get_images),
):
    try:
        plan, added = await eat_plan_meal(session, user, index, images=images)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e))
    return EatOut(plan=plan, added=[MealOut.model_validate(m) for m in added])
