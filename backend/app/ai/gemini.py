from __future__ import annotations

import base64
import json
from typing import AsyncIterator, Optional

import httpx

from .base import FoodProvider, ProviderError
from .prompt import SYSTEM_PROMPT, USER_PROMPT

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_STREAM_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
# Matn so'rovlarida (ratsion, chat) chuqur "o'ylash" shart emas — 2-6 baravar tezroq javob beradi
TEXT_THINKING = {"thinkingLevel": "low"}


class GeminiProvider(FoodProvider):
    name = "gemini"

    async def _call(self, image: bytes, mime_type: str, user_prompt: str = USER_PROMPT) -> str:
        parts = [
            {"inline_data": {"mime_type": mime_type, "data": base64.b64encode(image).decode()}},
            {"text": user_prompt},
        ]
        return await self._generate(SYSTEM_PROMPT, parts, temperature=0.2)

    async def _call_text(self, system: str, user: str, temperature: float, json_output: bool = True) -> str:
        return await self._generate(system, [{"text": user}], temperature=temperature,
                                    timeout=httpx.Timeout(self.text_timeout, connect=10), json_output=json_output,
                                    thinking=TEXT_THINKING)

    async def stream_text(self, system: str, user: str, temperature: float = 0.8,
                          json_output: bool = True) -> AsyncIterator[str]:
        """Javobni bo'lak-bo'lak (SSE) qaytaradi — birinchi taom ~1-2 soniyada ko'rinadi."""
        payload = self._payload(system, [{"text": user}], temperature, json_output, TEXT_THINKING)
        try:
            async with self.client.stream("POST", GEMINI_STREAM_URL.format(model=self.model),
                                          headers={"x-goog-api-key": self.api_key}, json=payload,
                                          timeout=httpx.Timeout(self.text_timeout, connect=10)) as resp:
                if resp.status_code >= 400:
                    await resp.aread()
                    self._raise_for_status(resp)
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        data = json.loads(line[5:].strip())
                        parts = data["candidates"][0]["content"]["parts"]
                    except (ValueError, KeyError, IndexError, TypeError):
                        continue
                    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                    if text:
                        yield text
        except httpx.TimeoutException as e:
            raise ProviderError(self.name, f"timeout: {e!r}") from e
        except httpx.HTTPError as e:
            raise ProviderError(self.name, f"tarmoq xatosi: {e!r}") from e

    @staticmethod
    def _payload(system: str, parts: list, temperature: float, json_output: bool, thinking: Optional[dict]) -> dict:
        config: dict = {"temperature": temperature}
        if json_output:
            config["responseMimeType"] = "application/json"
        if thinking:
            config["thinkingConfig"] = thinking
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }

    async def _call_vision(self, system: str, user: str, image: bytes, temperature: float) -> str:
        parts = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(image).decode()}},
                 {"text": user}]
        return await self._generate(system, parts, temperature=temperature,
                                    timeout=httpx.Timeout(self.text_timeout, connect=10), thinking=TEXT_THINKING)

    async def _generate(self, system: str, parts: list, temperature: float, timeout=httpx.USE_CLIENT_DEFAULT,
                        json_output: bool = True, thinking: Optional[dict] = None) -> str:
        payload = self._payload(system, parts, temperature, json_output, thinking)
        resp = await self.client.post(
            GEMINI_URL.format(model=self.model),
            headers={"x-goog-api-key": self.api_key},
            json=payload,
            timeout=timeout,
        )
        if thinking and resp.status_code == 400 and "thinking" in resp.text.lower():
            # Bu model "thinkingConfig"ni qo'llamaydi — oddiy so'rov bilan qayta
            payload["generationConfig"].pop("thinkingConfig", None)
            resp = await self.client.post(GEMINI_URL.format(model=self.model),
                                          headers={"x-goog-api-key": self.api_key}, json=payload, timeout=timeout)
        self._raise_for_status(resp)
        data = resp.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            # "O'ylash" qismlari (thought) javobga kirmaydi
            return "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except (KeyError, IndexError, TypeError) as e:
            reason = data.get("promptFeedback") or data.get("candidates", [{}])[0].get("finishReason")
            raise ProviderError(self.name, f"bo'sh javob: {reason}") from e
