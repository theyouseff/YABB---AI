"""Ovqat rasmini AI orqali sinash.

Ishga tushirish (backend/ papkasidan):
    python -m scripts.recognize samples/osh.jpg
    python -m scripts.recognize samples/osh.jpg --grams 300
    python -m scripts.recognize samples/osh.jpg --provider groq    # faqat bitta provayder
    python -m scripts.recognize samples/ --compare                 # papkadagi hamma rasm, har provayder alohida
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import mimetypes
from pathlib import Path
from typing import List, Optional

from app.ai import AllProvidersFailed, FoodRecognizerChain, ProviderError, make_http_client
from app.ai.factory import build_providers
from app.config import get_settings

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def collect_images(path: Path) -> List[Path]:
    if path.is_dir():
        return sorted(p for p in path.iterdir() if p.suffix.lower() in IMAGE_EXT)
    return [path]


def print_result(result, grams: Optional[float]) -> None:
    if not result.is_food or not result.items:
        print("   Rasmda ovqat topilmadi")
        return
    for item in result.items:
        g = grams or item.estimated_grams or 100
        n = item.nutrition_for(g)
        print(
            f"   • {item.name} ({item.name_en or '-'}), ishonch {item.confidence:.0%}\n"
            f"     100 g: {item.kcal_100g:.0f} kkal | {g:.0f} g → {n.kcal:.0f} kkal, "
            f"O {n.protein:.1f} g, Y {n.fat:.1f} g, U {n.carbs:.1f} g"
        )


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    ap.add_argument("--grams", type=float, default=None)
    ap.add_argument("--provider", default=None, help="gemini | groq | openrouter")
    ap.add_argument("--compare", action="store_true", help="har provayderni alohida sinash")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)

    settings = get_settings()
    images = collect_images(args.path)
    if not images:
        raise SystemExit(f"Rasm topilmadi: {args.path}")

    async with make_http_client(settings) as client:
        providers = build_providers(settings, client)
        if args.provider:
            providers = [p for p in providers if p.name == args.provider]
        if not providers:
            raise SystemExit("Hech bir provayder sozlanmagan — .env dagi kalitlarni tekshiring")

        for img in images:
            data = img.read_bytes()
            mime = mimetypes.guess_type(img.name)[0] or "image/jpeg"
            print(f"\n📷 {img.name}")
            if args.compare:
                for p in providers:
                    try:
                        r = await asyncio.wait_for(p.recognize(data, mime), settings.ai_timeout_seconds)
                        print(f"  [{p.name} / {p.model}]")
                        print_result(r, args.grams)
                    except (ProviderError, asyncio.TimeoutError) as e:
                        print(f"  [{p.name}] ❌ {str(e) or 'timeout'}")
                continue
            chain = FoodRecognizerChain(providers, settings.ai_timeout_seconds)
            try:
                outcome = await chain.recognize(data, mime)
            except AllProvidersFailed as e:
                print(f"  ❌ {e}")
                continue
            for a in outcome.attempts:
                status = "✅" if a.ok else f"❌ {a.error}"
                print(f"  {a.provider} ({a.latency_ms} ms): {status}")
            print_result(outcome.result, args.grams)


if __name__ == "__main__":
    asyncio.run(main())
