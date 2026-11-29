from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

# .env loyiha ildizida turadi (backend/ dan bir pog'ona yuqori)
ROOT_DIR = Path(__file__).resolve().parents[2]


def clean_database_url(raw: str) -> str:
    """Nusxalashda qo'shilib qolgan narsalarni tozalaydi: bo'sh joy, qo'shtirnoq, `DATABASE_URL=` prefiksi,
    `psql '...'` buyrug'i. Masalan: ' DATABASE_URL_UNPOOLED="postgresql://..." ' → 'postgresql://...'."""
    url = (raw or "").strip()
    if url.startswith("psql"):
        url = url[4:].strip()
    if "=" in url.split("://", 1)[0]:  # NAME=postgresql://...
        url = url.split("=", 1)[1].strip()
    url = url.strip().strip("'\"").strip()
    return "".join(url.split())  # ichidagi yangi qator / bo'sh joylar


def describe_database_url(raw: str) -> str:
    """Xato xabari uchun: parolsiz, faqat tuzilishi (nima noto'g'ri ekanini ko'rish uchun)."""
    url = clean_database_url(raw)
    if not url:
        return "bo'sh"
    scheme = url.split("://", 1)[0] if "://" in url else "(sxema yo'q)"
    host = url.rsplit("@", 1)[-1].split("/", 1)[0] if "@" in url else "(host yo'q)"
    return f"sxema={scheme}, host={host}, uzunligi={len(url)}"


# Rasmni yaxshi tushunadigan bepul OpenRouter modellari (2026-11 sinovi: Nemotron VL aniq, lekin 20–45 s)
OPENROUTER_PINNED = ["nvidia/nemotron-3.5-super-vl:free", "google/gemma-4-31b-it:free"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: str = ""

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.6-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite"

    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    # Shtrix kodni internetdan qidiradigan modellar (Groq'ning browser_search vositasi bilan, bepul)
    barcode_search_models: str = "openai/gpt-oss-120b,openai/gpt-oss-20b"

    openrouter_api_key: str = ""
    # Oxirgi zaxira: aniq belgilangan bepul rasm-modellar, eng oxirida tasodifiy bepul model
    openrouter_model: str = "nvidia/nemotron-3.5-super-vl:free,google/gemma-4-31b-it:free,openrouter/free"

    ai_provider_order: str = "gemini,groq,openrouter"
    # Foydalanuvchi kutib turgan ratsion so'rovlari uchun eng tez modellar (birinchi navbatda sinaladi)
    fast_plan_models: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    ai_timeout_seconds: float = 25.0

    # --- Ilova ---
    app_env: str = "dev"  # dev | prod
    database_url: str = "sqlite+aiosqlite:///./kaloriya.db"
    # Bir foydalanuvchi bir kunda nechta rasm tahlil qila oladi (bepul AI limitini himoya qilish)
    daily_ai_limit: int = 50
    max_upload_mb: int = 10
    # initData necha soniyagacha amal qiladi
    init_data_max_age: int = 24 * 3600
    cors_origins: str = "http://localhost:5173"
    # Faqat dev rejimida: Telegram'siz brauzerdan sinash uchun foydalanuvchi ID
    dev_user_id: int = 0
    default_timezone: str = "Asia/Tashkent"

    # --- Telegram bot ---
    # off | polling (lokal, noutbukda) | webhook (serverda)
    bot_mode: str = "off"
    # Mini App manzili (https). Bo'sh bo'lsa "Ilovani ochish" tugmasi chiqmaydi
    webapp_url: str = ""
    # Serverning ochiq https manzili, masalan https://kaloriya.example.uz
    webhook_base_url: str = ""
    webhook_secret: str = ""

    # Build qilingan Mini App papkasi (bo'sh bo'lsa frontend/dist)
    frontend_dist: str = ""

    # Rasmlar (ovqat rasmlari, ratsion taomlari) saqlanadigan papka. Bo'sh bo'lsa backend/media
    media_dir: str = ""
    # disk — rasmlar papkada (lokal, VPS); db — bazada (Render kabi vaqtinchalik diskli hosting)
    media_storage: str = "disk"
    # Render avtomatik beradi (https://<nom>.onrender.com) — webhook manzili berilmasa shu ishlatiladi
    render_external_url: str = ""
    # Ratsion taomlari uchun internetdan fotolar (Openverse + Wikimedia, AI tanlaydi). Sifati yetarli
    # bo'lmagani uchun o'chirilgan — ratsion rasmsiz ko'rsatiladi. Yoqish: DISH_IMAGES=true
    pexels_api_key: str = ""
    dish_images: bool = False
    # Fon vazifalari: ratsionni tunda oldindan tuzish, rasmlarni tayyorlash (testlarda o'chiriladi)
    background_jobs: bool = True
    # Ratsionlar necha daqiqada bir tekshiriladi (Neon bepul bazasi bo'sh vaqtda "uxlashi" uchun 60 yetarli)
    plan_check_minutes: int = 15
    # Bepul Render uxlab qolmasligi uchun o'z ochiq manziliga ping (daqiqa; 0 — o'chiq). Faqat prod'da va
    # ochiq manzil (RENDER_EXTERNAL_URL yoki WEBHOOK_BASE_URL) ma'lum bo'lsa ishlaydi
    keepalive_minutes: int = 10
    # Kun yakuni hisoboti vaqti (foydalanuvchi vaqt zonasida, HH:MM)
    summary_time: str = "21:30"

    @property
    def summary_at(self):
        from datetime import time

        try:
            h, m = (int(x) for x in self.summary_time.split(":"))
            return time(h, m)
        except ValueError:
            return time(21, 30)

    @property
    def media_in_db(self) -> bool:
        return self.media_storage.lower() == "db"

    @property
    def public_base_url(self) -> str:
        return (self.webhook_base_url or self.render_external_url).rstrip("/")

    @property
    def media_path(self) -> Path:
        return Path(self.media_dir) if self.media_dir else ROOT_DIR / "backend" / "media"

    @property
    def frontend_dist_path(self) -> Path:
        return Path(self.frontend_dist) if self.frontend_dist else ROOT_DIR / "frontend" / "dist"

    @property
    def webhook_secret_token(self) -> str:
        import hashlib
        import re

        secret = self.webhook_secret.strip()
        # Telegram faqat A-Z a-z 0-9 _ - (1-256 belgi) qabul qiladi. Render yaratgan qiymatda + / = bo'lishi
        # mumkin — bunday holda undan barqaror xesh yasaymiz.
        if secret and re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret):
            return secret
        seed = secret or f"webhook:{self.bot_token}"  # berilmagan bo'lsa bot tokenidan
        return hashlib.sha256(seed.encode()).hexdigest()[:48]

    def models_for(self, provider: str) -> List[str]:
        models = [m.strip() for m in getattr(self, f"{provider}_model").split(",") if m.strip()]
        if provider == "openrouter" and models == ["openrouter/free"]:
            # Eski sozlama (faqat tasodifiy model) — oldiga sinab ko'rilgan rasm-modellarni qo'yamiz
            models = OPENROUTER_PINNED + models
        return models

    @property
    def barcode_search_model_list(self) -> List[str]:
        return [m.strip() for m in self.barcode_search_models.split(",") if m.strip()]

    @property
    def fast_plan_model_list(self) -> List[str]:
        return [m.strip() for m in self.fast_plan_models.split(",") if m.strip()]

    @property
    def provider_order(self) -> List[str]:
        return [p.strip().lower() for p in self.ai_provider_order.split(",") if p.strip()]

    @property
    def is_dev(self) -> bool:
        # Render (yoki boshqa server) ichida hech qachon dev rejim bo'lmaydi — APP_ENV tasodifan o'chib qolsa
        # ham "Telegram'siz kirish" (DEV_USER_ID) va API hujjatlari ochilib qolmasin
        if os.environ.get("RENDER") or os.environ.get("KALORIYA_SERVER"):
            return False
        return self.app_env.lower() == "dev"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def async_database_url(self) -> str:
        """Neon/Supabase bergan oddiy postgres URL'ni asyncpg formatiga o'tkazadi."""
        url = clean_database_url(self.database_url)
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                url = "postgresql+asyncpg://" + url[len(prefix):]
        if url.startswith("postgresql+asyncpg://"):
            # asyncpg sslmode/channel_binding parametrlarini tushunmaydi
            url = url.replace("sslmode=require", "ssl=require")
            url = url.replace("&channel_binding=require", "").replace("channel_binding=require&", "")
            url = url.replace("?channel_binding=require", "")
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
