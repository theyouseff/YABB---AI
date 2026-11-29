"""Umumiy himoya: tezlik cheklovi, so'rov hajmi chegarasi, xavfsizlik sarlavhalari.

- Tezlik cheklovi (foydalanuvchi bo'yicha, xotirada): AI so'rovlari (rasm, matn, shtrix kod, trener, ratsion)
  daqiqasiga cheklangan — kimdir skript bilan yuzlab so'rov yuborib bepul AI limitini yeb qo'ymasin.
  Kunlik limitlar (services) bunga qo'shimcha.
- So'rov hajmi: Content-Length katta bo'lsa — tana o'qilmasdan rad etiladi.
- Sarlavhalar: MIME almashtirish (nosniff), referer sizib chiqishi, API'ni iframe'ga joylash, brauzer
  imkoniyatlari (kamera/mikrofon/joylashuv) API javoblarida o'chiq.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

from fastapi import Depends, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from .deps import get_current_user
from .models import User


class RateLimiter:
    """Sirpanuvchi oyna: `limit` ta so'rov `window` soniyada (foydalanuvchi + toifa bo'yicha)."""

    def __init__(self) -> None:
        self._hits: Dict[Tuple[str, int], Deque[float]] = defaultdict(deque)

    def check(self, bucket: str, user_id: int, limit: int, window: float, now: float = 0.0) -> float:
        """0 — ruxsat; aks holda necha soniyadan keyin urinish mumkin."""
        now = now or time.monotonic()
        q = self._hits[(bucket, user_id)]
        while q and now - q[0] >= window:
            q.popleft()
        if len(q) >= limit:
            return max(1.0, window - (now - q[0]))
        q.append(now)
        if len(self._hits) > 50_000:  # xotira o'smasin
            for key in [k for k, v in self._hits.items() if not v][:10_000]:
                self._hits.pop(key, None)
        return 0.0

    def reset(self) -> None:
        self._hits.clear()


# toifa: (so'rovlar, soniya)
LIMITS = {
    "ai": (10, 60),       # rasm/matn tanish, shtrix kod AI, yorliq: daqiqasiga 10 ta
    "chat": (8, 60),      # trener: daqiqasiga 8 ta savol
    "plan": (6, 60),      # ratsion tuzish / boshqa variant
    "lookup": (40, 60),   # shtrix kod bazadan qidirish (AI'siz)
}


def rate_limit(bucket: str):
    limit, window = LIMITS[bucket]

    async def dep(request: Request, user: User = Depends(get_current_user)) -> User:
        limiter: RateLimiter = request.app.state.limiter  # har ilova nusxasining o'zi (testlar aralashmasin)
        wait = limiter.check(bucket, user.id, limit, window)
        if wait:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                f"Juda ko'p so'rov. {int(wait)} soniyadan keyin qayta urinib ko'ring.",
                                headers={"Retry-After": str(int(wait))})
        return user

    return dep


API_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Resource-Policy": "cross-origin",  # Mini App (boshqa domen) rasmlarni ko'ra olsin
}


def miniapp_csp(api_origin: str = "") -> str:
    """Mini App uchun Content-Security-Policy (frontend/vercel.json dagi bilan bir xil).
    Faqat o'z skriptlari va Telegram SDK; rasm/so'rov faqat API va Open Food Facts'ga; Telegram iframe'iga ruxsat."""
    return "; ".join([
        "default-src 'self'",
        "script-src 'self' https://telegram.org 'wasm-unsafe-eval'",
        "style-src 'self' 'unsafe-inline'",
        f"img-src 'self' data: blob: {api_origin} https://images.openfoodfacts.org".replace("  ", " "),
        f"connect-src 'self' {api_origin}".strip(),
        "media-src 'self' blob:",
        "font-src 'self' data:",
        "worker-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org",
    ])


MINIAPP_HEADERS = {
    "Content-Security-Policy": miniapp_csp(),
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=(), payment=(), usb=(), bluetooth=()",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


class SecurityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_body_bytes: int):
        super().__init__(app)
        self.max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next):
        length = request.headers.get("content-length")
        if length is not None:
            try:
                too_big = int(length) > self.max_body_bytes
            except ValueError:
                return JSONResponse({"detail": "Noto'g'ri so'rov"}, status_code=400)
            if too_big:
                return JSONResponse({"detail": "Fayl juda katta"}, status_code=413)
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/api") or path.startswith("/media") or path.startswith("/tg"):
            for k, v in API_HEADERS.items():
                response.headers.setdefault(k, v)
        else:  # Mini App sahifalari (backend ham tarqatadi)
            for k, v in MINIAPP_HEADERS.items():
                response.headers.setdefault(k, v)
        if path.startswith("/media/meals/"):
            # Foydalanuvchi ovqat rasmi: ommaviy keshlarda saqlanmasin, qidiruvga tushmasin
            response.headers["Cache-Control"] = "private, max-age=2592000, immutable"
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response
