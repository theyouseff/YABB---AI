from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import AsyncIterator, Callable, Generic, List, Optional, Sequence, TypeVar

from .base import FoodProvider, ProviderError
from .schemas import FoodResult

log = logging.getLogger(__name__)


@dataclass
class Attempt:
    provider: str
    model: str
    ok: bool
    latency_ms: int
    error: Optional[str] = None


@dataclass
class RecognitionOutcome:
    result: FoodResult
    attempts: List[Attempt] = field(default_factory=list)


T = TypeVar("T")


@dataclass
class GenerationOutcome(Generic[T]):
    value: T
    provider: str
    model: str
    attempts: List[Attempt] = field(default_factory=list)


class AllProvidersFailed(Exception):
    def __init__(self, attempts: List[Attempt]):
        self.attempts = attempts
        summary = "; ".join(f"{a.provider}: {a.error}" for a in attempts) or "provayder sozlanmagan"
        super().__init__(f"Hech bir AI provayder javob bermadi — {summary}")


class FoodRecognizerChain:
    """Provayderlarni tartib bilan sinaydi: birinchisi asosiy, qolganlari zaxira."""

    def __init__(self, providers: Sequence[FoodProvider], timeout_seconds: float = 25.0):
        self.providers = list(providers)
        self.timeout_seconds = timeout_seconds

    def prefer(self, models: Sequence[str]) -> "FoodRecognizerChain":
        """Shu modellar birinchi turadigan nusxa (masalan tezkor so'rovlar uchun yengil modellar)."""
        rank = {m: i for i, m in enumerate(models)}
        ordered = sorted(self.providers, key=lambda p: rank.get(p.model, len(rank)))
        return FoodRecognizerChain(ordered, self.timeout_seconds)

    async def stream(self, system: str, user: str, temperature: float = 0.8, timeout_seconds: Optional[float] = None,
                     attempts: Optional[List[Attempt]] = None) -> AsyncIterator[str]:
        """Matnni bo'lak-bo'lak beradi. Provayder birinchi bo'lakdan OLDIN yiqilsa — keyingisiga o'tiladi;
        bo'laklar kela boshlagandan keyin yiqilsa — ProviderError (chaqiruvchi zaxira yo'lini tanlaydi).
        `attempts` ro'yxatiga urinishlar yoziladi."""
        attempts = attempts if attempts is not None else []
        timeout = timeout_seconds or self.timeout_seconds
        for provider in self.providers:
            started = time.perf_counter()
            got_any = False
            try:
                agen = provider.stream_text(system, user, temperature).__aiter__()
                while True:
                    try:
                        chunk = await asyncio.wait_for(agen.__anext__(), timeout=timeout)
                    except StopAsyncIteration:
                        break
                    got_any = True
                    yield chunk
            except (ProviderError, asyncio.TimeoutError) as e:
                error = str(e)[:500] or f"{timeout}s timeout"
                attempts.append(Attempt(provider.name, provider.model, False, _ms(started), error))
                log.warning("AI provayder %s (oqim) ishlamadi: %s", provider.name, error)
                if got_any:
                    raise ProviderError(provider.name, error)
                continue
            attempts.append(Attempt(provider.name, provider.model, True, _ms(started)))
            return
        raise AllProvidersFailed(attempts)

    async def recognize(self, image: bytes, mime_type: str = "image/jpeg",
                        hint: Optional[str] = None) -> RecognitionOutcome:
        attempts: List[Attempt] = []
        for provider in self.providers:
            started = time.perf_counter()
            try:
                result = await asyncio.wait_for(
                    provider.recognize(image, mime_type, hint),
                    timeout=max(self.timeout_seconds, provider.recognize_timeout or 0),
                )
            except (ProviderError, asyncio.TimeoutError) as e:
                error = str(e) or f"{self.timeout_seconds}s timeout"
                attempts.append(Attempt(provider.name, provider.model, False, _ms(started), error))
                log.warning("AI provayder %s ishlamadi: %s", provider.name, error)
                continue
            except Exception as e:  # kutilmagan xato ham zanjirni to'xtatmasin
                attempts.append(Attempt(provider.name, provider.model, False, _ms(started), repr(e)))
                log.exception("AI provayder %s kutilmagan xato", provider.name)
                continue
            attempts.append(Attempt(provider.name, provider.model, True, _ms(started)))
            return RecognitionOutcome(result=result, attempts=attempts)
        raise AllProvidersFailed(attempts)

    async def generate(
        self,
        system: str,
        user: str,
        parse: Callable[[str], T],
        temperature: float = 0.8,
        timeout_seconds: Optional[float] = None,
        json_output: bool = True,
        image: Optional[bytes] = None,
    ) -> GenerationOutcome[T]:
        """Matn so'rovi. Javobni `parse` tekshiradi; yaroqsiz bo'lsa ham keyingi provayderga o'tiladi."""
        timeout = timeout_seconds or self.timeout_seconds
        attempts: List[Attempt] = []
        for provider in self.providers:
            started = time.perf_counter()
            try:
                text = await asyncio.wait_for(provider.generate_text(system, user, temperature, json_output, image=image),
                                              timeout=timeout)
                value = parse(text)
            except (ProviderError, asyncio.TimeoutError, ValueError) as e:
                error = str(e)[:500] or f"{timeout}s timeout"
                attempts.append(Attempt(provider.name, provider.model, False, _ms(started), error))
                log.warning("AI provayder %s (matn) ishlamadi: %s", provider.name, error)
                continue
            except Exception as e:
                attempts.append(Attempt(provider.name, provider.model, False, _ms(started), repr(e)))
                log.exception("AI provayder %s (matn) kutilmagan xato", provider.name)
                continue
            attempts.append(Attempt(provider.name, provider.model, True, _ms(started)))
            return GenerationOutcome(value, provider.name, provider.model, attempts)
        raise AllProvidersFailed(attempts)


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
