"""Kalitlar ishlashini va .env dagi modellar mavjudligini tekshiradi.

Ishga tushirish (backend/ papkasidan):
    python -m scripts.check_models
"""
from __future__ import annotations

import asyncio
from typing import List, Tuple

import httpx

from app.config import get_settings

OK, BAD = "✅", "❌"


async def check_gemini(c: httpx.AsyncClient, key: str, model: str) -> Tuple[bool, str, List[str]]:
    r = await c.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": key},
        params={"pageSize": 200},
    )
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}: {r.text[:200]}", []
    names = [m["name"].removeprefix("models/")
             for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    flash = sorted(n for n in names if "flash" in n)
    return model in names, "", flash


async def check_groq(c: httpx.AsyncClient, key: str, model: str) -> Tuple[bool, str, List[str]]:
    r = await c.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {key}"})
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}: {r.text[:200]}", []
    data = r.json().get("data", [])
    ids = [m["id"] for m in data]
    vision = sorted(m["id"] for m in data if "image" in m.get("input_modalities", []))
    return model in ids, "", vision


async def check_openrouter(c: httpx.AsyncClient, key: str, model: str) -> Tuple[bool, str, List[str]]:
    r = await c.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"})
    if r.status_code != 200:
        return False, f"Kalit xato — HTTP {r.status_code}: {r.text[:200]}", []
    r = await c.get("https://openrouter.ai/api/v1/models")
    models = r.json().get("data", [])
    ids = {m["id"] for m in models}
    free_vision = sorted(
        m["id"]
        for m in models
        if m["id"].endswith(":free")
        and "image" in (m.get("architecture") or {}).get("input_modalities", [])
    )
    return model in ids, "", free_vision


async def main() -> None:
    s = get_settings()
    checks = [
        ("gemini", s.gemini_api_key, s.gemini_model, check_gemini),
        ("groq", s.groq_api_key, s.groq_model, check_groq),
        ("openrouter", s.openrouter_api_key, s.openrouter_model, check_openrouter),
    ]
    print(f"Bot token: {OK if s.bot_token else BAD + ' yo`q'}\n")
    async with httpx.AsyncClient(timeout=20) as c:
        for name, key, model, fn in checks:
            print(f"── {name} ──")
            if not key:
                print(f"  {BAD} kalit .env da yo'q\n")
                continue
            models = [m.strip() for m in model.split(",") if m.strip()]
            try:
                results = [await fn(c, key, m) for m in models]
            except httpx.HTTPError as e:
                print(f"  {BAD} tarmoq xatosi: {e!r}\n")
                continue
            err = next((r[1] for r in results if r[1]), "")
            if err:
                print(f"  {BAD} {err}\n")
                continue
            print(f"  {OK} kalit ishlaydi")
            for m, (found, _, _) in zip(models, results):
                print(f"  {OK if found else BAD} model '{m}' {'mavjud' if found else 'TOPILMADI'}")
            options = results[0][2]
            if options:
                print("  Mos modellar:", ", ".join(options[:15]))
            print()


if __name__ == "__main__":
    asyncio.run(main())
