from __future__ import annotations

from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import FoodRecognizerChain
from ..deps import get_chain, get_current_user, get_session
from ..models import User
from ..security import rate_limit
from ..services import AIUnavailable, ChatLimitReached, ask_trainer, chat_history, clear_chat

router = APIRouter(prefix="/chat", tags=["AI trener"])


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    created_at: datetime


class ChatReplyOut(BaseModel):
    question: ChatMessageOut
    reply: ChatMessageOut


@router.get("", response_model=List[ChatMessageOut])
async def get_history(
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await chat_history(session, user.id, limit)


@router.post("", response_model=ChatReplyOut)
async def send(
    body: ChatIn,
    user: User = Depends(rate_limit("chat")),
    session: AsyncSession = Depends(get_session),
    chain: FoodRecognizerChain = Depends(get_chain),
):
    if not body.text.strip():
        raise HTTPException(422, "Savol bo'sh")
    try:
        q, r = await ask_trainer(session, chain, user, body.text)
    except ChatLimitReached as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(e))
    except AIUnavailable as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    return ChatReplyOut(question=ChatMessageOut.model_validate(q), reply=ChatMessageOut.model_validate(r))


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    await clear_chat(session, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
