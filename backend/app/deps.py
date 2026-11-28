from __future__ import annotations

from typing import AsyncIterator, Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from .ai import FoodRecognizerChain
from .config import Settings
from .models import User
from .services import get_or_create_user
from .telegram_auth import InitDataError, TelegramUser, validate_init_data


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_chain(request: Request) -> FoodRecognizerChain:
    return request.app.state.chain


def get_fast_chain(request: Request) -> FoodRecognizerChain:
    return getattr(request.app.state, "fast_chain", None) or request.app.state.chain


def schedule_plan_prep(request: Request, user_id: int) -> None:
    """Fonda: bugungi ratsion + keyingi variant (rasmlari bilan) oldindan tayyorlansin."""
    if request.app.state.settings.background_jobs:
        request.app.state.scheduler.schedule(user_id)


def get_images(request: Request):
    return request.app.state.images


def get_store(request: Request):
    return request.app.state.store


def get_scheduler(request: Request):
    return request.app.state.scheduler


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessionmaker() as session:
        yield session


def _tg_user_from_header(authorization: Optional[str], settings: Settings) -> TelegramUser:
    # Mini App har so'rovda "Authorization: tma <initData>" yuboradi
    if authorization and authorization.startswith("tma "):
        try:
            return validate_init_data(authorization[4:], settings.bot_token, settings.init_data_max_age)
        except InitDataError as e:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Telegram ma'lumoti yaroqsiz: {e}")
    if settings.is_dev and settings.dev_user_id:
        return TelegramUser(id=settings.dev_user_id, first_name="Dev")
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Ilovani Telegram ichidan oching")


async def get_current_user(
    authorization: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings_dep),
    session: AsyncSession = Depends(get_session),
) -> User:
    tg = _tg_user_from_header(authorization, settings)
    return await get_or_create_user(session, tg, settings)
