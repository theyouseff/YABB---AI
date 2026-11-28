"""Telegram Mini App initData tekshiruvi.

https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qsl


class InitDataError(Exception):
    pass


@dataclass
class TelegramUser:
    id: int
    first_name: str = ""
    username: Optional[str] = None
    language_code: Optional[str] = None


def _secret_key(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()


def sign_init_data(fields: dict, bot_token: str) -> str:
    """initData hash'ini hisoblaydi (testlar va lokal sinov uchun)."""
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()) if k != "hash")
    return hmac.new(_secret_key(bot_token), check.encode(), hashlib.sha256).hexdigest()


def validate_init_data(init_data: str, bot_token: str, max_age: int = 86400) -> TelegramUser:
    if not bot_token:
        raise InitDataError("BOT_TOKEN sozlanmagan")
    fields = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    received = fields.pop("hash", None)
    if not received:
        raise InitDataError("hash yo'q")

    expected = sign_init_data(fields, bot_token)
    if not hmac.compare_digest(expected, received):
        raise InitDataError("imzo noto'g'ri")

    try:
        auth_date = int(fields.get("auth_date", "0"))
    except ValueError as e:
        raise InitDataError("auth_date noto'g'ri") from e
    if max_age and time.time() - auth_date > max_age:
        raise InitDataError("initData eskirgan")

    try:
        user = json.loads(fields["user"])
        return TelegramUser(
            id=int(user["id"]),
            first_name=user.get("first_name", ""),
            username=user.get("username"),
            language_code=user.get("language_code"),
        )
    except (KeyError, ValueError, TypeError) as e:
        raise InitDataError("user maydoni noto'g'ri") from e
