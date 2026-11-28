from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, TypeDecorator
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class UTCDateTime(TypeDecorator):
    """Har doim UTC'da saqlaydi va timezone bilan qaytaradi (SQLite'da ham)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> AsyncEngine:
    kwargs = {}
    if not url.startswith("sqlite"):
        # pre_ping + recycle: Neon kabi "uxlaydigan" bazada uzilgan ulanishlar qayta ochiladi
        kwargs.update(pool_pre_ping=True, pool_recycle=240, pool_size=3, max_overflow=4)
    try:
        return create_async_engine(url, **kwargs)
    except Exception as e:  # noto'g'ri DATABASE_URL — parolni ko'rsatmasdan tushunarli xabar
        from .config import describe_database_url

        raise RuntimeError(f"DATABASE_URL noto'g'ri ({describe_database_url(url)}). Neon'dagi "
                           f"'postgresql://...' qatorini to'liq qo'ying.") from None


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)
