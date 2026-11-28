from __future__ import annotations

import base64

import httpx

from .base import FoodProvider, ProviderError
from .prompt import SYSTEM_PROMPT, USER_PROMPT

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiProvider(FoodProvider):
    name = "gemini"

    async def _call(self, image: bytes, mime_type: str) -> str:
        parts = [
            {"inline_data": {"mime_type": mime_type, "data": base64.b64encode(image).decode()}},
            {"text": USER_PROMPT},
        ]
        return await self._generate(SYSTEM_PROMPT, parts, temperature=0.2)

    async def _call_text(self, system: str, user: str, temperature: float, json_output: bool = True) -> str:
        return await self._generate(system, [{"text": user}], temperature=temperature,
                                    timeout=httpx.Timeout(self.text_timeout, connect=10), json_output=json_output)

    async def _call_vision(self, system: str, user: str, image: bytes, temperature: float) -> str:
        parts = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(image).decode()}},
                 {"text": user}]
        return await self._generate(system, parts, temperature=temperature,
                                    timeout=httpx.Timeout(self.text_timeout, connect=10))

    async def _generate(self, system: str, parts: list, temperature: float, timeout=httpx.USE_CLIENT_DEFAULT,
                        json_output: bool = True) -> str:
        config = {"temperature": temperature}
        if json_output:
            config["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }
        resp = await self.client.post(
            GEMINI_URL.format(model=self.model),
            headers={"x-goog-api-key": self.api_key},
            json=payload,
            timeout=timeout,
        )
        self._raise_for_status(resp)
        data = resp.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            # "O'ylash" qismlari (thought) javobga kirmaydi
            return "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except (KeyError, IndexError, TypeError) as e:
            reason = data.get("promptFeedback") or data.get("candidates", [{}])[0].get("finishReason")
            raise ProviderError(self.name, f"bo'sh javob: {reason}") from e
