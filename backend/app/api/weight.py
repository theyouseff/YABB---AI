from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..deps import get_current_user, get_scheduler, get_session, get_settings_dep
from ..models import User
from ..adaptive import MIN_LOGGED_DAYS, MIN_SPAN_DAYS, MIN_WEIGHINS, collect
from ..schemas import AdaptiveIn, AdaptiveOut, AdaptiveSaved, WeightIn, WeightOut, WeightSaved
from ..services import reset_today_plan_if_untouched
from ..tracking import apply_goals, goals_for, refresh_goals, save_weight, weight_history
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


async def adaptive_status(session: AsyncSession, user: User) -> AdaptiveOut:
    obs = await collect(session, user)
    formula, used = goals_for(user, adaptive=False), goals_for(user)
    ready = bool(user.adaptive_enabled and user.adaptive_tdee is not None and user.adaptive_weight)
    return AdaptiveOut(
        enabled=user.adaptive_enabled, ready=ready,
        formula_tdee=formula.tdee if formula else None,
        tdee=used.tdee if used else None,
        observed_tdee=user.adaptive_tdee,
        weight=user.adaptive_weight or 0,
        daily_kcal=user.daily_kcal_goal,
        avg_intake=round(obs.avg_intake) if obs.avg_intake is not None else None,
        kg_per_week=obs.kg_per_week,
        logged_days=obs.logged_days, weighins=obs.weighins, span_days=obs.span_days,
        need_logged_days=MIN_LOGGED_DAYS, need_weighins=MIN_WEIGHINS, need_span_days=MIN_SPAN_DAYS,
    )


@router.get("/adaptive", response_model=AdaptiveOut)
async def get_adaptive(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Moslashuvchan TDEE: haqiqiy sarf ovqat va vazn tarixidan (kuniga bir marta yangilanadi)."""
    if await refresh_goals(session, user):
        await reset_today_plan_if_untouched(session, user)
    return await adaptive_status(session, user)


@router.put("/adaptive", response_model=AdaptiveSaved)
async def set_adaptive(
    body: AdaptiveIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    scheduler=Depends(get_scheduler),
    settings: Settings = Depends(get_settings_dep),
):
    """Yoqish/o'chirish. O'chirilsa me'yor faqat formula bo'yicha hisoblanadi."""
    old_kcal = user.daily_kcal_goal
    user.adaptive_enabled = body.enabled
    if body.enabled:
        await refresh_goals(session, user, force=True)
    else:
        apply_goals(user)
        await session.commit()
    if user.daily_kcal_goal != old_kcal:
        # Me'yor o'zgardi — bugungi ratsion (hali hech narsa yeyilmagan bo'lsa) yangidan tuziladi
        await reset_today_plan_if_untouched(session, user)
        if settings.background_jobs:
            scheduler.schedule(user.id)
    return AdaptiveSaved(me=to_me(user), adaptive=await adaptive_status(session, user))
