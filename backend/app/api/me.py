from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import utcnow
from ..config import Settings
from ..deps import get_current_user, get_scheduler, get_session, get_settings_dep
from ..models import User
from ..nutrition import Plan, calculate_plan, pace_options
from ..schemas import MeOut, MeUpdate, PlanOut, ProfileIn, ProfileSaved
from ..services import reset_today_plan_if_untouched
from ..tracking import adaptive_adjust, log_profile_weight, water_goal_ml

router = APIRouter(tags=["profil"])


def to_me(user: User) -> MeOut:
    out = MeOut.model_validate(user)
    out.onboarded = user.onboarded_at is not None
    out.age = date.today().year - user.birth_year if user.birth_year else None
    out.water_goal_ml = water_goal_ml(user.weight_kg)
    return out


def _profile_args(p: ProfileIn) -> dict:
    return dict(sex=p.sex, age=p.age, height_cm=p.height_cm, weight_kg=p.weight_kg,
                activity=p.activity, goal=p.goal, target_weight_kg=p.target_weight_kg, gain_type=p.gain_type)


def plan_for(p: ProfileIn, user: Optional[User] = None) -> Plan:
    """user berilsa — uning haqiqiy sarfi (moslashuvchan TDEE) ham hisobga olinadi."""
    return calculate_plan(**_profile_args(p), pace=p.pace, tdee_adjust=adaptive_adjust(user) if user else None)


def plan_out(p: ProfileIn, plan: Plan) -> PlanOut:
    options = pace_options(**_profile_args(p)) if p.goal != "maintain" else []
    return PlanOut(**asdict(plan), options=options)


@router.get("/me", response_model=MeOut)
async def get_me(user: User = Depends(get_current_user), scheduler=Depends(get_scheduler),
                 settings: Settings = Depends(get_settings_dep)):
    # Ilova ochilishi bilan bugungi ratsion fonda tayyorlana boshlaydi (bor bo'lsa — hech narsa qilmaydi)
    if user.onboarded_at is not None and settings.background_jobs:
        scheduler.schedule(user.id)
    return to_me(user)


@router.patch("/me", response_model=MeOut)
async def update_me(
    body: MeUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    for field, value in body.model_dump(exclude_unset=True).items():
        if field in ("summary_enabled", "water_reminder") and value is None:
            continue  # ustun NULL bo'la olmaydi
        setattr(user, field, value)
    await session.commit()
    return to_me(user)


@router.post("/profile/preview", response_model=PlanOut)
async def preview_plan(body: ProfileIn, _: User = Depends(get_current_user)):
    """Saqlamasdan hisoblab ko'rsatadi (anketaning oxirgi qadamida)."""
    return plan_out(body, plan_for(body))


@router.put("/profile", response_model=ProfileSaved)
async def save_profile(
    body: ProfileIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    scheduler=Depends(get_scheduler),
    settings: Settings = Depends(get_settings_dep),
):
    plan = plan_for(body, user)
    user.first_name = body.first_name
    user.last_name = body.last_name or None
    user.sex = body.sex
    user.birth_year = date.today().year - body.age
    user.height_cm = body.height_cm
    user.weight_kg = body.weight_kg
    user.goal = body.goal
    user.target_weight_kg = body.target_weight_kg
    user.pace = body.pace
    user.gain_type = body.gain_type if body.goal == "gain" else None
    user.activity = body.activity
    # Hisoblangan me'yor kunlik maqsadga yoziladi (keyin Sozlamalardan qo'lda o'zgartirish mumkin)
    user.daily_kcal_goal = plan.daily_kcal
    user.protein_goal = plan.protein_g
    user.fat_goal = plan.fat_g
    user.carbs_goal = plan.carbs_g
    if user.onboarded_at is None:
        user.onboarded_at = utcnow()
    await log_profile_weight(session, user)  # vazn grafigi uchun
    await session.commit()
    # Me'yor o'zgardi — bugungi ratsion (agar hali hech narsa yeyilmagan bo'lsa) yangidan tuziladi
    await reset_today_plan_if_untouched(session, user)
    if settings.background_jobs:
        scheduler.schedule(user.id)
    return ProfileSaved(me=to_me(user), plan=plan_out(body, plan))
