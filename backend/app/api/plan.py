from __future__ import annotations

from typing import List

import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import FoodRecognizerChain
from ..deps import get_chain, get_current_user, get_fast_chain, get_images, get_session, schedule_plan_prep
from ..mealplan import PlanOut
from ..models import User
from ..security import rate_limit
from ..schemas import MealOut
from ..services import (
    AIUnavailable, NotOnboarded, NoVariantsLeft, eat_plan_meal, get_today_plan, stream_today_plan,
)

router = APIRouter(prefix="/plan", tags=["ratsion"])


class EatOut(BaseModel):
    plan: PlanOut
    added: List[MealOut]


class ProductsIn(BaseModel):
    products: str = Field(min_length=3, max_length=500)


class StreamIn(BaseModel):
    products: str = Field(default="", max_length=500)


def _http_error(e: Exception) -> HTTPException:
    if isinstance(e, NotOnboarded):
        return HTTPException(status.HTTP_409_CONFLICT, str(e))
    if isinstance(e, NoVariantsLeft):
        return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(e))
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))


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
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_chain),
    images=Depends(get_images),
):
    """Bugungi ratsion. Odatda fonda oldindan tuzilgan bo'ladi; bo'lmasa shu yerda tuziladi."""
    plan = await _plan(session, chain, user, regenerate=False, images=images)
    schedule_plan_prep(request, user.id)
    return plan


@router.post("/today/regenerate", response_model=PlanOut)
async def regenerate_plan(
    request: Request,
    user: User = Depends(rate_limit("plan")),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_fast_chain),
    images=Depends(get_images),
):
    """Boshqa variant: fonda tayyorlab qo'yilgan bo'lsa — darhol, bo'lmasa tez model bilan."""
    plan = await _plan(session, chain, user, regenerate=True, images=images)
    schedule_plan_prep(request, user.id)
    return plan


@router.post("/today/from-products", response_model=PlanOut)
async def plan_from_products(
    request: Request,
    body: ProductsIn,
    user: User = Depends(rate_limit("plan")),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_fast_chain),
    images=Depends(get_images),
):
    """"O'zimdagi mahsulotlardan ratsion": AI faqat foydalanuvchi yozgan mahsulotlardan tuzadi."""
    if not body.products.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Mahsulotlarni yozing")
    plan = await _plan(session, chain, user, regenerate=True, images=images, products=body.products)
    schedule_plan_prep(request, user.id)
    return plan


@router.post("/today/stream")
async def plan_stream(
    request: Request,
    body: StreamIn,
    user: User = Depends(rate_limit("plan")),
    chain: FoodRecognizerChain = Depends(get_fast_chain),
    images=Depends(get_images),
):
    """Boshqa variant yoki "o'zimdagi mahsulotlardan" — oqim bilan (NDJSON): har bir taom tayyor bo'lishi
    bilan {"type":"meal"} qatori, oxirida {"type":"plan"} yoki {"type":"error"}.
    Tayyor variant bo'lsa — birinchi qatorning o'zi "plan" (kutishsiz)."""
    sessionmaker = request.app.state.sessionmaker
    session = sessionmaker()  # oqim tugaguncha yashaydi (dependency sessiyasi javobdan oldin yopilishi mumkin)
    try:
        db_user = await session.get(User, user.id)
        events = stream_today_plan(session, chain, db_user, images=images, products=body.products)
        first = await events.__anext__()
    except (NotOnboarded, NoVariantsLeft, AIUnavailable) as e:
        await session.close()
        raise _http_error(e)
    except BaseException:
        await session.close()
        raise

    async def lines():
        try:
            yield json.dumps(first, ensure_ascii=False) + "\n"
            async for ev in events:
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        finally:
            await session.close()
            schedule_plan_prep(request, user.id)

    return StreamingResponse(lines(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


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
