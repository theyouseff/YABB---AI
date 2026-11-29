"""Suv eslatmasi: qachon yuboriladi, qachon yo'q."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.db import Base, make_engine, make_sessionmaker
from app.models import User, WaterLog
from app.reminders import WaterReminderScheduler, expected_ml, reminder_due
from tests.test_api import auth, client, make_client  # noqa: F401
from tests.test_summary import FakeBot

# Toshkent (UTC+5): 15:00 mahalliy = 10:00 UTC
AFTERNOON = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
NIGHT = datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)  # 23:00 mahalliy


def test_expected_ml():
    local = AFTERNOON.astimezone(timezone(timedelta(hours=5)))
    assert expected_ml(2400, local) == 1200  # 09:00–21:00 ning yarmi
    assert expected_ml(2400, local.replace(hour=8)) == 0
    assert expected_ml(2400, local.replace(hour=22)) == 2400


def test_reminder_due_rules():
    u = User(id=1, timezone="Asia/Tashkent", weight_kg=70, water_reminder=True)  # me'yor 2.5 L
    assert reminder_due(u, 0, AFTERNOON)
    assert not reminder_due(u, 1100, AFTERNOON)  # orqada emas (kutilgan ~1250)
    assert not reminder_due(u, 0, NIGHT)  # tunda yuborilmaydi
    u.water_reminded_at = AFTERNOON - timedelta(hours=1)
    assert not reminder_due(u, 0, AFTERNOON)  # 2 soat o'tmagan
    u.water_reminded_at = AFTERNOON - timedelta(hours=3)
    assert reminder_due(u, 0, AFTERNOON)


@pytest.mark.asyncio
async def test_scheduler_sends_and_respects_toggle(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path}/w.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = make_sessionmaker(engine)
    async with sm() as s:
        s.add_all([
            User(id=1, first_name="A", weight_kg=70, water_reminder=True),
            User(id=2, first_name="B", weight_kg=70),  # yoqmagan
            User(id=3, first_name="C", weight_kg=70, water_reminder=True),  # yetarli ichgan
            User(id=4, first_name="D", weight_kg=70, water_reminder=True),  # botni bloklagan
        ])
        s.add(WaterLog(user_id=3, ml=2000, created_at=AFTERNOON - timedelta(hours=1)))
        await s.commit()
    bot = FakeBot(fail_for={4})
    sched = WaterReminderScheduler(sm, bot, "https://app")
    assert await sched.run_once(AFTERNOON) == 1
    assert [c for c, _ in bot.sent] == [1] and "Suv ichish vaqti" in bot.sent[0][1]
    assert await sched.run_once(AFTERNOON + timedelta(minutes=30)) == 0  # 2 soat kutadi
    async with sm() as s:
        assert (await s.get(User, 4)).water_reminder is False
    await engine.dispose()


@pytest.mark.asyncio
async def test_me_water_reminder_toggle(client):  # noqa: F811
    assert (await client.get("/api/me", headers=auth())).json()["water_reminder"] is False
    r = await client.patch("/api/me", headers=auth(), json={"water_reminder": True})
    assert r.status_code == 200 and r.json()["water_reminder"] is True
