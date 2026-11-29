"""Uyg'oq tutish: o'z ochiq manziliga ping."""
from __future__ import annotations

import httpx
import pytest

from app.config import Settings
from app.keepalive import KeepAlive


@pytest.mark.asyncio
async def test_ping_counts_success_and_failure():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200 if len(calls) == 1 else 502, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        ka = KeepAlive("https://yabb-ai-api.onrender.com/", 600, client)
        assert await ka.ping() is True
        assert await ka.ping() is False
    assert calls[0] == "https://yabb-ai-api.onrender.com/api/health"
    assert (ka.ok, ka.failed) == (1, 1)


def test_public_url_from_render_env(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://x.onrender.com/")
    assert Settings(_env_file=None).public_base_url == "https://x.onrender.com"
