from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import AllProvidersFailed, FoodRecognizerChain
from .. import barcode as bc
from ..barcode import LABEL_SYSTEM_PROMPT, LABEL_USER_PROMPT, lookup, parse_label, save_label, valid_code
from ..config import Settings
from ..deps import get_chain, get_current_user, get_session, get_settings_dep
from ..images import BadImage, prepare_image
from ..models import AILog, BarcodeProduct, User
from ..services import used_today
from ..security import rate_limit

router = APIRouter(prefix="/barcode", tags=["shtrix kod"])
log = logging.getLogger(__name__)


class BarcodeOut(BaseModel):
    code: str
    name: str
    brand: Optional[str] = None
    kcal_100g: float
    protein_100g: float
    fat_100g: float
    carbs_100g: float
    package_g: Optional[float] = None
    serving_g: Optional[float] = None
    image_url: Optional[str] = None
    source: str  # off | label | web | guess
    suggested_grams: float  # "Qancha yedingiz?" uchun: porsiya, kichik qadoq yoki 100 g


def _out(p: BarcodeProduct) -> BarcodeOut:
    if p.serving_g and 5 <= p.serving_g <= 1000:
        grams = p.serving_g
    elif p.package_g and 5 <= p.package_g <= 600:  # kichik qadoq (shokolad, yogurt, ichimlik) — odatda butunini
        grams = p.package_g
    else:
        grams = 100
    return BarcodeOut(code=p.code, name=p.name, brand=p.brand, kcal_100g=p.kcal_100g, protein_100g=p.protein_100g,
                      fat_100g=p.fat_100g, carbs_100g=p.carbs_100g, package_g=p.package_g, serving_g=p.serving_g,
                      image_url=p.image_url, source=p.source, suggested_grams=round(grams))


def _check(code: str) -> str:
    code = (code or "").strip()
    if not valid_code(code):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Shtrix kod 8–14 ta raqamdan iborat bo'ladi")
    return code


@router.get("/{code}", response_model=BarcodeOut)
async def get_product(
    code: str,
    request: Request,
    _: User = Depends(rate_limit("lookup")),
    session: AsyncSession = Depends(get_session),
):
    """Mahsulot: avval o'z bazamiz, keyin Open Food Facts. Topilmasa — 404 (ilova yorliqni rasmga olishni so'raydi)."""
    product = await lookup(session, request.app.state.http, _check(code))
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bu mahsulot bazada yo'q")
    return _out(product)


@router.post("/{code}/label", response_model=BarcodeOut)
async def read_label(
    code: str,
    photo: UploadFile = File(...),
    user: User = Depends(rate_limit("ai")),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_chain),
    settings: Settings = Depends(get_settings_dep),
):
    """Yorliq (ozuqaviy qiymat jadvali) rasmi: AI qiymatlarni o'qiydi, mahsulot shu kod bilan bazaga yoziladi."""
    code = _check(code)
    if await used_today(session, user.id) >= settings.daily_ai_limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Bugungi AI limiti tugadi ({settings.daily_ai_limit} ta). Ertaga yana urinib ko'ring.")
    raw = await photo.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(raw) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Rasm juda katta")
    try:
        image, _mime = await asyncio.to_thread(prepare_image, raw)
    except BadImage as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    try:
        out = await chain.generate(LABEL_SYSTEM_PROMPT, LABEL_USER_PROMPT, parse_label, temperature=0.1,
                                   timeout_seconds=40, image=image)
        attempts = out.attempts
    except AllProvidersFailed as e:
        out, attempts = None, e.attempts
    for a in attempts:  # kunlik AI limitiga kiradi (kind=recognize)
        session.add(AILog(user_id=user.id, provider=a.provider, model=a.model, ok=a.ok,
                          latency_ms=a.latency_ms, error=(a.error or None) and a.error[:1000]))
    await session.commit()
    if out is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "AI hozir javob bermayapti. Birozdan keyin urinib ko'ring.")
    label = out.value
    if not label.is_food or label.kcal_100g <= 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Yorliqdagi qiymatlarni o'qib bo'lmadi. Ozuqaviy qiymat jadvalini yaqindan, yorug'da oling.")
    return _out(await save_label(session, code, label, user.id))


@router.post("/{code}/identify", response_model=BarcodeOut)
async def identify(
    code: str,
    request: Request,
    photo: Optional[UploadFile] = File(default=None),
    user: User = Depends(rate_limit("ai")),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_chain),
    settings: Settings = Depends(get_settings_dep),
):
    """Bazada yo'q mahsulot: 1) AI internetdan shtrix kodni qidiradi (Groq browser_search);
    2) topilmasa — skanerlash paytidagi qadoq rasmidan AI taniydi. Natija bazaga yoziladi (hamma uchun).
    Hech biri topa olmasa — 404 (ilova yorliqni rasmga olishni taklif qiladi)."""
    code = _check(code)
    if await used_today(session, user.id) >= settings.daily_ai_limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Bugungi AI limiti tugadi ({settings.daily_ai_limit} ta). Ertaga yana urinib ko'ring.")
    image = None
    if photo is not None:
        raw = await photo.read(settings.max_upload_mb * 1024 * 1024 + 1)
        if 0 < len(raw) <= settings.max_upload_mb * 1024 * 1024:
            try:
                image, _mime = await asyncio.to_thread(prepare_image, raw)
            except BadImage:
                image = None

    # Internet va rasm bir vaqtda — qaysi biri yaxshiroq bo'lsa, o'shani olamiz
    web_task = asyncio.create_task(
        bc.web_search(request.app.state.http, settings.groq_api_key, settings.barcode_search_model_list, code))
    photo_out = None
    attempts = []
    if image is not None:
        try:
            out = await chain.generate(bc.PHOTO_SYSTEM_PROMPT, bc.PHOTO_USER_PROMPT.format(code=code), bc.parse_photo,
                                       temperature=0.1, timeout_seconds=40, image=image)
            photo_out, attempts = out.value, out.attempts
        except AllProvidersFailed as e:
            attempts = e.attempts
    web = await web_task

    for a in attempts:
        session.add(AILog(user_id=user.id, provider=a.provider, model=a.model, ok=a.ok,
                          latency_ms=a.latency_ms, error=(a.error or None) and a.error[:1000]))
    session.add(AILog(user_id=user.id, provider="groq-search", model=",".join(settings.barcode_search_model_list)[:128],
                      ok=web is not None, latency_ms=0, kind="barcode"))
    await session.commit()

    photo_ok = photo_out is not None and photo_out.is_food and photo_out.kcal_100g > 0 and photo_out.name
    if web and photo_ok and not bc.agree(web.kcal_100g, photo_out.kcal_100g):
        # Internet va qadoq rasmi bir-biriga zid (masalan 13 va 44 kkal) — ikkalasiga ham to'liq ishonib bo'lmaydi:
        # natija "taxminiy" bo'ladi, ilova yorliqni rasmga olishni taklif qiladi
        log.warning("Shtrix kod %s: internet %.0f kkal, rasm %.0f kkal — zid", code, web.kcal_100g, photo_out.kcal_100g)
        web.estimated = True
        photo_out.estimated = True
    # Tartib: internetdagi aniq qiymatlar > rasmdagi o'qilgan jadval > internet nomi bo'yicha taxmin > rasm taxmini
    candidates = [
        (web, "web") if web and not web.estimated else None,
        (photo_out, "label") if photo_ok and not photo_out.estimated else None,
        (web, "web") if web else None,
        (photo_out, "label") if photo_ok else None,
    ]
    best = next((c for c in candidates if c), None)
    if best is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mahsulot topilmadi")
    return _out(await bc.save_found(session, code, best[0], user.id, best[1]))
