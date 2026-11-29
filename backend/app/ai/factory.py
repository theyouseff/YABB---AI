from __future__ import annotations

import logging
from typing import Dict, List, Type

import httpx

from ..config import Settings
from .base import FoodProvider
from .chain import FoodRecognizerChain
from .gemini import GeminiProvider
from .openai_compat import GroqProvider, OpenRouterProvider

log = logging.getLogger(__name__)

PROVIDERS: Dict[str, Type[FoodProvider]] = {
    "gemini": GeminiProvider,
    "groq": GroqProvider,
    "openrouter": OpenRouterProvider,
}


def build_providers(settings: Settings, client: httpx.AsyncClient) -> List[FoodProvider]:
    providers: List[FoodProvider] = []
    for name in settings.provider_order:
        cls = PROVIDERS.get(name)
        if cls is None:
            log.warning("Noma'lum AI provayder: %s", name)
            continue
        keys = [k.strip() for k in getattr(settings, f"{name}_api_key").split(",") if k.strip()]
        models = [m.strip() for m in getattr(settings, f"{name}_model").split(",") if m.strip()]
        if not keys:
            log.info("%s kaliti yo'q — zanjirdan chiqarildi", name)
            continue
        # Bir provayderning bir nechta modeli va kaliti bo'lishi mumkin (har bir kalit — alohida Google loyihasi,
        # limiti alohida): GEMINI_MODEL=gemini-3.6-flash,gemini-3.5-flash-lite, GEMINI_API_KEY=kalit1,kalit2.
        # Tartib: avval eng kuchli model barcha kalitlar bilan, keyin keyingi model — kuchli model uzoqroq ishlaydi.
        for model in models:
            for key in keys:
                providers.append(cls(key, model, client))
    return providers


def build_chain(settings: Settings, client: httpx.AsyncClient) -> FoodRecognizerChain:
    return FoodRecognizerChain(build_providers(settings, client), settings.ai_timeout_seconds)


def make_http_client(settings: Settings) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(settings.ai_timeout_seconds, connect=10))
