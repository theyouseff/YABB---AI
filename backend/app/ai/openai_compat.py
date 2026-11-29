from __future__ import annotations

import base64
from typing import Dict, Optional

import httpx

from .base import FoodProvider, ProviderError
from .prompt import SYSTEM_PROMPT, USER_PROMPT


class OpenAICompatProvider(FoodProvider):
    """OpenAI chat/completions formatidagi API'lar (Groq, OpenRouter)."""

    base_url: str = ""
    json_mode: bool = True
    max_tokens: int = 2000
    text_max_tokens: int = 4000

    def _extra_headers(self) -> Dict[str, str]:
        return {}

    async def _call(self, image: bytes, mime_type: str, user_prompt: str = USER_PROMPT) -> str:
        data_url = f"data:{mime_type};base64,{base64.b64encode(image).decode()}"
        return await self._chat([
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ], temperature=0.2,
            timeout=httpx.Timeout(self.recognize_timeout, connect=10) if self.recognize_timeout else httpx.USE_CLIENT_DEFAULT)

    async def _call_vision(self, system: str, user: str, image: bytes, temperature: float) -> str:
        data_url = f"data:image/jpeg;base64,{base64.b64encode(image).decode()}"
        return await self._chat([
            {"role": "system", "content": system},
            {"role": "user", "content": [{"type": "text", "text": user},
                                         {"type": "image_url", "image_url": {"url": data_url}}]},
        ], temperature=temperature, timeout=httpx.Timeout(self.text_timeout, connect=10))

    async def _call_text(self, system: str, user: str, temperature: float, json_output: bool = True) -> str:
        return await self._chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=temperature,
            max_tokens=self.text_max_tokens,
            timeout=httpx.Timeout(self.text_timeout, connect=10),
            json_output=json_output,
        )

    async def _chat(self, messages: list, temperature: float, max_tokens: Optional[int] = None,
                    timeout=httpx.USE_CLIENT_DEFAULT, json_output: bool = True) -> str:
        payload = {
            "model": self.model,
            "temperature": temperature,
            "max_tokens": max_tokens or self.max_tokens,
            "messages": messages,
        }
        if self.json_mode and json_output:
            payload["response_format"] = {"type": "json_object"}
        resp = await self.client.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}", **self._extra_headers()},
            json=payload,
            timeout=timeout,
        )
        self._raise_for_status(resp)
        data = resp.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(self.name, f"kutilmagan javob: {str(data)[:200]}") from e
        if not content:
            raise ProviderError(self.name, "bo'sh javob")
        return content


class GroqProvider(OpenAICompatProvider):
    name = "groq"
    base_url = "https://api.groq.com/openai/v1"
    # Groq bepul tarifida daqiqasiga 1000 output token limiti bor — so'rov undan oshmasligi kerak
    max_tokens = 950
    text_max_tokens = 950


class OpenRouterProvider(OpenAICompatProvider):
    name = "openrouter"
    base_url = "https://openrouter.ai/api/v1"
    # Bepul modellarning hammasi ham json_object rejimini qo'llamaydi
    json_mode = False
    # Ba'zi bepul modellar avval "o'ylaydi" — bunga ham joy kerak
    max_tokens = 4000
    text_max_tokens = 8000

    recognize_timeout = 60.0  # Nemotron VL kabi bepul rasm-modellar 20–45 s o'ylaydi

    def _extra_headers(self) -> Dict[str, str]:
        return {"X-Title": "Kaloriya AI"}

    async def _chat(self, messages: list, temperature: float, max_tokens: Optional[int] = None,
                    timeout=httpx.USE_CLIENT_DEFAULT, json_output: bool = True) -> str:
        # "openrouter/free" har safar tasodifiy bepul modelni tanlaydi — ba'zilari bo'sh javob
        # qaytaradi. Shunda bir marta qayta urinamiz (router boshqa modelni tanlaydi).
        try:
            return await super()._chat(messages, temperature, max_tokens, timeout, json_output)
        except ProviderError as e:
            if "bo'sh javob" not in str(e):
                raise
            return await super()._chat(messages, temperature, max_tokens, timeout, json_output)
