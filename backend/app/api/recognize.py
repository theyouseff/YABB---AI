from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import FoodRecognizerChain
from ..config import Settings
from ..deps import get_chain, get_current_user, get_session, get_settings_dep, get_store
from ..models import User
from ..schemas import MealOut, NutritionOut, RecognizedItem, RecognizeOut
from ..services import AIUnavailable, BadImage, LimitReached, TooLarge, recognize_and_save

router = APIRouter(tags=["AI"])


@router.post("/recognize", response_model=RecognizeOut)
async def recognize(
    photo: UploadFile = File(...),
    auto_save: bool = Query(default=True, description="Topilgan ovqatlarni bugungi ro'yxatga o'zi saqlash"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_chain),
    settings: Settings = Depends(get_settings_dep),
    store=Depends(get_store),
):
    raw = await photo.read(settings.max_upload_mb * 1024 * 1024 + 1)
    try:
        rr = await recognize_and_save(session, chain, settings, user, raw, auto_save=auto_save, store=store)
    except LimitReached as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(e))
    except TooLarge as e:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, str(e))
    except BadImage as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    except AIUnavailable as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))

    items = []
    for it in rr.result.items:
        grams = round(it.estimated_grams or 100)
        items.append(RecognizedItem(
            name=it.name, name_en=it.name_en, confidence=it.confidence,
            kcal_100g=it.kcal_100g, protein_100g=it.protein_100g,
            fat_100g=it.fat_100g, carbs_100g=it.carbs_100g,
            suggested_grams=grams, suggested=NutritionOut(**it.nutrition_for(grams).model_dump()),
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
    )
