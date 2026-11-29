"""Himoya: rasm yuklash, tezlik cheklovi, dev rejim, sarlavhalar."""
from __future__ import annotations

import io

import pytest
from PIL import Image

from app.config import Settings
from app.images import BadImage, prepare_image
from app.security import RateLimiter
from tests.test_api import FakeProvider, auth, client, jpeg_bytes, make_client  # noqa: F401


def _jpeg_with_gps() -> bytes:
    img = Image.new("RGB", (800, 600), (200, 120, 40))
    exif = Image.Exif()
    exif[0x010F] = "SecretPhone"          # Make
    exif[0x8825] = {2: (41.0, 18.0, 0.0)}  # GPSInfo (Toshkent)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def test_exif_and_gps_are_stripped():
    raw = _jpeg_with_gps()
    assert b"SecretPhone" in raw
    out, mime = prepare_image(raw)
    assert mime == "image/jpeg" and b"SecretPhone" not in out
    assert not Image.open(io.BytesIO(out)).getexif()


@pytest.mark.parametrize("data", [
    b"<html><script>alert(1)</script></html>",
    b"%PDF-1.7 fake",
    b"PK\x03\x04zipfile",
    b"",
    b"\xff\xd8\xff\xe0broken-jpeg",
])
def test_non_images_rejected(data):
    with pytest.raises(BadImage):
        prepare_image(data)


def test_decompression_bomb_rejected():
    # Kichik PNG fayl, lekin 20000×20000 piksel (400 MP) — ochilsa ~1.2 GB xotira
    buf = io.BytesIO()
    Image.new("1", (20000, 20000)).save(buf, format="PNG", optimize=True)
    assert len(buf.getvalue()) < 2_000_000
    with pytest.raises(BadImage):
        prepare_image(buf.getvalue())


def test_animated_gif_first_frame_only():
    frames = [Image.new("RGB", (100, 100), c) for c in ((255, 0, 0), (0, 255, 0))]
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:])
    out, _ = prepare_image(buf.getvalue())
    assert Image.open(io.BytesIO(out)).format == "JPEG"


def test_rate_limiter_window():
    rl = RateLimiter()
    assert all(rl.check("ai", 1, 3, 60, now=100.0 + i) == 0 for i in range(3))
    assert rl.check("ai", 1, 3, 60, now=103.0) > 0     # 4-chisi — rad
    assert rl.check("ai", 2, 3, 60, now=103.0) == 0    # boshqa foydalanuvchi — alohida
    assert rl.check("ai", 1, 3, 60, now=161.0) == 0    # oyna o'tdi


@pytest.mark.asyncio
async def test_recognize_rate_limited(make_client):  # noqa: F811
    c = await make_client([FakeProvider()])
    codes = []
    for _ in range(11):
        r = await c.post("/api/recognize?auto_save=false", headers=auth(),
                         files={"photo": ("p.jpg", jpeg_bytes((300, 300)), "image/jpeg")})
        codes.append(r.status_code)
    assert codes[:10] == [200] * 10 and codes[10] == 429
    assert "Retry-After" in r.headers


@pytest.mark.asyncio
async def test_upload_non_image_rejected(make_client):  # noqa: F811
    c = await make_client([FakeProvider()])
    r = await c.post("/api/recognize", headers=auth(), files={"photo": ("x.jpg", b"<svg onload=alert(1)>", "image/jpeg")})
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_oversized_body_rejected_before_reading(make_client):  # noqa: F811
    c = await make_client([FakeProvider()])
    r = await c.post("/api/recognize", headers={**auth(), "content-length": str(500 * 1024 * 1024)}, content=b"x")
    assert r.status_code == 413


@pytest.mark.asyncio
async def test_security_headers(client):  # noqa: F811
    r = await client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "camera=()" in r.headers["permissions-policy"]


def test_dev_mode_never_on_server(monkeypatch):
    s = Settings(_env_file=None, app_env="dev", dev_user_id=1)
    assert s.is_dev
    monkeypatch.setenv("RENDER", "true")
    assert not s.is_dev  # Render ichida APP_ENV o'chib qolsa ham — Telegram'siz kirish yo'q


@pytest.mark.asyncio
async def test_no_access_without_telegram_in_prod(make_client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RENDER", "true")
    c = await make_client([FakeProvider()])
    assert (await c.get("/api/me")).status_code == 401
    assert (await c.get("/api/me", headers={"Authorization": "tma user=%7B%22id%22%3A1%7D&hash=abc"})).status_code == 401
