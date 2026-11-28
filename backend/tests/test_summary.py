from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

import pytest

from app.db import Base, make_engine, make_sessionmaker
from app.models import Meal, User
from app.summary import (
    DayTotals, Goals, SummaryScheduler, advice, build_summary, protein_fix, summary_text, verdict,
)

G = Goals(kcal=2400, protein=170, fat=72, carbs=270, kind="lose")
DAY = date(2026, 11, 28)


def test_good_day_text():
    t = DayTotals(kcal=2300, protein=165, fat=70, carbs=260, count=4)
    text = summary_text(t, G, DAY, streak=3)
    assert "Kun yakuni · 28-noyabr" in text and "🏆" in text
    assert "Oqsil: <b>165</b> / 170 g  ✅" in text
    assert "3 kun</b> ketma-ket" in text
    assert len(text) < 700  # qisqa


def test_low_protein_gets_concrete_food_advice():
    t = DayTotals(kcal=2200, protein=110, fat=70, carbs=280, count=3)
    text = summary_text(t, G, DAY)
    assert "⚠️ 60 g kam" in text
    assert "Oqsilni to'ldiring" in text and "tovuq" in text


def test_over_kcal_when_losing_is_top_priority():
    t = DayTotals(kcal=2900, protein=100, fat=110, carbs=350, count=5)
    assert "oshdi" in verdict(t, G)
    assert advice(t, G).startswith("Kechki ovqatni yengilroq")


def test_gain_goal_under_eating():
    g = Goals(kcal=3000, protein=150, fat=90, carbs=380, kind="gain")
    t = DayTotals(kcal=2300, protein=150, fat=80, carbs=300, count=3)
    assert "yetmadi" in verdict(t, g)


def test_empty_day_short_reminder():
    text = summary_text(DayTotals(), G, DAY)
    assert "hech narsa yozilmadi" in text and "Oqsil" not in text


@pytest.mark.parametrize("deficit,expect", [(10, "250 g qatiq"), (30, "150 g mol go'shti"), (60, "+")])
def test_protein_fix_picks_smallest_enough(deficit, expect):
    foods, grams = protein_fix(deficit)
    assert expect in foods and grams >= deficit * 0.8


class FakeBot:
    def __init__(self, fail_for=()):
        self.sent, self.fail_for = [], set(fail_for)

    async def send_message(self, chat_id, text, reply_markup=None):
        if chat_id in self.fail_for:
            from aiogram.exceptions import TelegramForbiddenError
            from aiogram.methods import SendMessage
            raise TelegramForbiddenError(method=SendMessage(chat_id=chat_id, text=text), message="blocked")
        self.sent.append((chat_id, text))


@pytest.mark.asyncio
async def test_scheduler_sends_once_per_day_and_skips_inactive(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path}/s.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = make_sessionmaker(engine)
    now = datetime.now(timezone.utc)
    async with sm() as s:
        s.add_all([
            User(id=1, first_name="A", daily_kcal_goal=2000, onboarded_at=now),  # bugun yegan
            User(id=2, first_name="B"),  # hech qachon yozmagan — bezovta qilinmaydi
            User(id=3, first_name="C", summary_enabled=False),  # o'chirgan
            User(id=4, first_name="D"),  # botni bloklagan
        ])
        for uid in (1, 4):
            m = Meal(user_id=uid, name="Osh", grams=300, kcal_100g=200, protein_100g=8, fat_100g=10,
                     carbs_100g=22, source="ai", eaten_at=now)
            m.recalc()
            s.add(m)
        await s.commit()

    bot = FakeBot(fail_for={4})
    sched = SummaryScheduler(sm, bot, at=time(0, 0))  # vaqti allaqachon kelgan
    assert await sched.run_once(now) == 1
    assert [c for c, _ in bot.sent] == [1] and "Kun yakuni" in bot.sent[0][1]
    assert await sched.run_once(now) == 0  # bugun qayta yuborilmaydi
    async with sm() as s:
        assert (await s.get(User, 4)).summary_enabled is False  # bloklagan — o'chirildi
        assert (await s.get(User, 2)).last_summary_on is not None

    late = SummaryScheduler(sm, FakeBot(), at=time(23, 59, 59))
    async with sm() as s:  # ertangi kun — lekin vaqti hali kelmagan
        u = await s.get(User, 1)
        u.last_summary_on = None
        await s.commit()
    tz_now = now.replace(hour=0, minute=1)
    assert await late.run_once(tz_now) == 0
    await engine.dispose()


@pytest.mark.asyncio
async def test_build_summary_streak(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path}/t.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = make_sessionmaker(engine)
    now = datetime.now(timezone.utc)
    async with sm() as s:
        s.add(User(id=1, first_name="A", daily_kcal_goal=2000, protein_goal=120, fat_goal=65, carbs_goal=230,
                   goal="maintain", onboarded_at=now))
        for d in range(3):  # 3 kun ketma-ket ~2000 kkal
            m = Meal(user_id=1, name="Taom", grams=1000, kcal_100g=200, protein_100g=12, fat_100g=6.5,
                     carbs_100g=23, source="ai", eaten_at=now - timedelta(days=d))
            m.recalc()
            s.add(m)
        await s.commit()
        text, t, recent = await build_summary(s, await s.get(User, 1))
    assert recent and t.count == 1
    assert "ketma-ket" in text
    await engine.dispose()
