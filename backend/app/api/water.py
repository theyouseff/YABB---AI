from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_session
from ..models import User
from ..schemas import WaterIn, WaterOut
from ..tracking import add_water, water_today

router = APIRouter(prefix="/water", tags=["suv"])


@router.get("/today", response_model=WaterOut)
async def get_water(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    return await water_today(session, user)


@router.post("", response_model=WaterOut)
async def post_water(body: WaterIn, user: User = Depends(get_current_user),
                     session: AsyncSession = Depends(get_session)):
    """Suv qo'shish (+250) yoki bekor qilish (−250). Jami 0 dan kam bo'lmaydi."""
    return await add_water(session, user, body.ml)
