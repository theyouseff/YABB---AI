from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def user_tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Asia/Tashkent")


def local_today(tz: ZoneInfo, now: Optional[datetime] = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(tz).date()


def day_bounds_utc(day: date, tz: ZoneInfo, days: int = 1) -> Tuple[datetime, datetime]:
    """Foydalanuvchi vaqt zonasidagi kun(lar) chegarasini UTC'da qaytaradi."""
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = datetime.combine(day + timedelta(days=days), time.min, tzinfo=tz)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)
