from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Dict, Optional

import httpx
from pydantic import ValidationError

from .schemas import FoodResult


class ProviderError(Exception):
    """Provayder javob bera olmadi (limit, tarmoq, noto'g'ri JSON va h.k.)."""

    def __init__(self, provider: str, message: str, *, retryable: bool = True):
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.retryable = retryable


class FoodProvider(ABC):
    name: str = "base"
    # Ratsion kabi uzun matn javoblari uchun HTTP kutish vaqti (rasm tahlilidan uzoqroq)
    text_timeout: float = 90.0
    # Rasm tahlili uchun alohida kutish vaqti (None — zanjirning umumiy vaqti). Sekin bepul zaxira modellarga
    # ko'proq vaqt beriladi: ular ishlamasa natija umuman chiqmaydi.
    recognize_timeout: Optional[float] = None

    def __init__(self, api_key: str, model: str, client: httpx.AsyncClient):
        self.api_key = api_key
        self.model = model
        self.client = client

    @abstractmethod
    async def _call(self, image: bytes, mime_type: str) -> str:
        """Modelga rasm yuboradi va xom matn javobini qaytaradi."""

    async def _call_text(self, system: str, user: str, temperature: float, json_output: bool = True) -> str:
        """Faqat matn so'rovi (ratsion, chat va h.k.). Provayder qo'llamasa — zaxiraga o'tiladi."""
        raise ProviderError(self.name, "matn so'rovi qo'llab-quvvatlanmaydi")

    async def _call_vision(self, system: str, user: str, image: bytes, temperature: float) -> str:
        """Ixtiyoriy rasm + matn so'rovi (JSON javob). Provayder qo'llamasa — zaxiraga o'tiladi."""
        raise ProviderError(self.name, "rasm+matn so'rovi qo'llab-quvvatlanmaydi")

    async def generate_text(self, system: str, user: str, temperature: float = 0.8, json_output: bool = True,
                            image: Optional[bytes] = None) -> str:
        try:
            if image is not None:
                return await self._call_vision(system, user, image, temperature)
            return await self._call_text(system, user, temperature, json_output)
        except httpx.TimeoutException as e:
            raise ProviderError(self.name, f"timeout: {e!r}") from e
        except httpx.HTTPError as e:
            raise ProviderError(self.name, f"tarmoq xatosi: {e!r}") from e

    async def stream_text(self, system: str, user: str, temperature: float = 0.8,
                          json_output: bool = True) -> AsyncIterator[str]:
        """Oqim qo'llamaydigan provayder — butun javob bitta bo'lak bo'lib keladi."""
        yield await self.generate_text(system, user, temperature, json_output)

    async def recognize(self, image: bytes, mime_type: str = "image/jpeg", hint: Optional[str] = None) -> FoodResult:
        try:
            if hint and hint.strip():
                from .prompt import user_prompt
                text = await self._call(image, mime_type, user_prompt(hint))
            else:
                text = await self._call(image, mime_type)
        except httpx.TimeoutException as e:
            raise ProviderError(self.name, f"timeout: {e!r}") from e
        except httpx.HTTPError as e:
            raise ProviderError(self.name, f"tarmoq xatosi: {e!r}") from e
        result = parse_food_json(text, self.name)
        result.provider = self.name
        result.model = self.model
        return result

    def _raise_for_status(self, resp: httpx.Response) -> None:
        if resp.status_code >= 400:
            body = resp.text[:300]
            raise ProviderError(self.name, f"HTTP {resp.status_code}: {body}")


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def _extract_json(text: str) -> Dict[str, Any]:
    cleaned = _FENCE_RE.sub("", text.strip()).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    # Matn ichidan birinchi { ... } blokni ajratib olish
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        return json.loads(cleaned[start : end + 1])
    raise json.JSONDecodeError("JSON topilmadi", cleaned, 0)


def parse_food_json(text: str, provider: str) -> FoodResult:
    try:
        data = _extract_json(text)
    except json.JSONDecodeError as e:
        raise ProviderError(provider, f"JSON emas: {text[:200]!r}") from e
    if isinstance(data, list):  # ba'zi modellar to'g'ridan-to'g'ri ro'yxat qaytaradi
        data = {"is_food": bool(data), "items": data}
    try:
        return FoodResult.model_validate(data)
    except ValidationError as e:
        raise ProviderError(provider, f"JSON sxemaga mos emas: {e.errors()[:2]}") from e
