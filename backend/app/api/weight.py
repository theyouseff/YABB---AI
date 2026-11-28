from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..deps import get_current_user, get_scheduler, get_session, get_settings_dep
from ..models import User
from ..schemas import WeightIn, WeightOut, WeightSaved
from ..services import reset_today_plan_if_untouched
from ..tracking import save_weight, weight_history
from .me import to_me

router = APIRouter(prefix="/weight", tags=["vazn"])


@router.get("", response_model=WeightOut)
async def get_weight(
    days: int = Query(default=90, ge=1, le=365),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await weight_history(session, user, days)


@router.post("", response_model=WeightSaved)
async def post_weight(
    body: WeightIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    scheduler=Depends(get_scheduler),
    settings: Settings = Depends(get_settings_dep),
):
    """Yangi vazn: tarixga yoziladi, profil yangilanadi va kunlik me'yor qayta hisoblanadi."""
    if await save_weight(session, user, body.kg):
        # Me'yor o'zgardi — bugungi ratsion (hali hech narsa yeyilmagan bo'lsa) yangidan tuziladi
        await reset_today_plan_if_untouched(session, user)
        if settings.background_jobs:
            scheduler.schedule(user.id)
    return WeightSaved(me=to_me(user), weight=await weight_history(session, user))
