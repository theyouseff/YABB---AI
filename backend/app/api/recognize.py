from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import FoodRecognizerChain
from ..config import Settings
from ..deps import get_chain, get_current_user, get_fast_chain, get_session, get_settings_dep, get_store
from ..models import User
from ..security import rate_limit
from ..schemas import MealOut, NutritionOut, RecognizedItem, RecognizeOut
from ..services import (
    AIUnavailable, BadImage, LimitReached, RecognitionResult, TooLarge, recognize_and_save, recognize_text_and_save,
)

router = APIRouter(tags=["AI"])


@router.post("/recognize", response_model=RecognizeOut)
async def recognize(
    photo: UploadFile = File(...),
    hint: Optional[str] = Form(default=None, max_length=300,
                               description="Ixtiyoriy izoh: 'bu chuchvara', '15 ta', 'yog\'siz' — AI shunga tayanadi"),
    auto_save: bool = Query(default=True, description="Topilgan ovqatlarni bugungi ro'yxatga o'zi saqlash"),
    user: User = Depends(rate_limit("ai")),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_chain),
    settings: Settings = Depends(get_settings_dep),
    store=Depends(get_store),
):
    raw = await photo.read(settings.max_upload_mb * 1024 * 1024 + 1)
    try:
        rr = await recognize_and_save(session, chain, settings, user, raw, auto_save=auto_save, store=store,
                                       hint=hint)
    except LimitReached as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(e))
    except TooLarge as e:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, str(e))
    except BadImage as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    except AIUnavailable as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))

    return _out(rr, user)


class TextIn(BaseModel):
    text: str = Field(min_length=2, max_length=500)


@router.post("/recognize/text", response_model=RecognizeOut)
async def recognize_text(
    body: TextIn,
    user: User = Depends(rate_limit("ai")),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_fast_chain),
    settings: Settings = Depends(get_settings_dep),
):
    """"Yozish": ovqatni so'z bilan yozish (masalan "2 ta somsa, 1 piyola choy") — AI hisoblab, o'zi saqlaydi."""
    if not body.text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Nima yeganingizni yozing")
    try:
        rr = await recognize_text_and_save(session, chain, settings, user, body.text)
    except LimitReached as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(e))
    except AIUnavailable as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    return _out(rr, user)


def _out(rr: RecognitionResult, user: User) -> RecognizeOut:
    items = []
    for it in rr.result.items:
        grams = round(it.estimated_grams or 100)
        items.append(RecognizedItem(
            name=it.name, name_en=it.name_en, confidence=it.confidence,
            kcal_100g=it.kcal_100g, protein_100g=it.protein_100g,
            fat_100g=it.fat_100g, carbs_100g=it.carbs_100g,
            suggested_grams=grams, suggested=NutritionOut(**it.nutrition_for(grams).model_dump()),
            ref=it.ref, ai_grams=it.ai_grams, calibrated=it.calibrated,
        ))
    return RecognizeOut(
        is_food=rr.result.is_food and bool(items),
        items=items,
        saved_meals=[MealOut.model_validate(m) for m in rr.saved],
        today_totals=rr.today_totals,
        goal_kcal=user.daily_kcal_goal,
        provider=rr.result.provider,
        model=rr.result.model,
        remaining_today=rr.remaining_today,
        photo=rr.photo,
    )
