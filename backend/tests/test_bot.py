"""Botni Telegram'ga ulanmasdan sinash: so'rovlar soxta sessiyada ushlanadi."""
from __future__ import annotations

import io
import itertools
import json
from datetime import datetime, timezone
from typing import AsyncGenerator, List

import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageText,
    GetFile,
    SendChatAction,
    SendMessage,
    TelegramMethod,
)
from aiogram.types import CallbackQuery, Chat, File, Message, PhotoSize, Update
from aiogram.types import User as TgUser
from PIL import Image
from sqlalchemy import select

from app.ai import FoodRecognizerChain, ProviderError
from app.ai.base import FoodProvider
from app.bot import create_dispatcher
from app.bot.handlers import parse_grams
from app.bot.texts import progress_bar
from app.config import Settings
from app.db import Base, make_engine, make_sessionmaker
from app.models import Meal

USER_ID = 111
CHAT = Chat(id=USER_ID, type="private")
FROM = TgUser(id=USER_ID, is_bot=False, first_name="Ali", language_code="uz")

SOMSA_JSON = json.dumps({"is_food": True, "items": [
    {"name": "Go'shtli somsa", "confidence": 0.95, "kcal_100g": 290, "protein_100g": 11,
     "fat_100g": 16, "carbs_100g": 26, "estimated_grams": 240},
    {"name": "Pomidor sousi", "confidence": 0.9, "kcal_100g": 35, "estimated_grams": 60},
]})


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (180, 120, 60)).save(buf, "JPEG")
    return buf.getvalue()


class FakeAI(FoodProvider):
    def __init__(self, reply=SOMSA_JSON, fail=False):
        super().__init__("k", "fake-model", client=None)  # type: ignore[arg-type]
        self.name, self.reply, self.fail = "fake", reply, fail

    async def _call(self, image, mime_type):
        if self.fail:
            raise ProviderError("fake", "503")
        return self.reply


class MockSession(BaseSession):
    """Telegram'ga yuborilgan har bir so'rovni yozib boradi."""

    def __init__(self):
        super().__init__()
        self.requests: List[TelegramMethod] = []
        self._ids = itertools.count(1000)

    async def make_request(self, bot: Bot, method: TelegramMethod, timeout=None):
        self.requests.append(method)
        if isinstance(method, (SendMessage, EditMessageText)):
            return Message(
                message_id=next(self._ids), date=datetime.now(timezone.utc), chat=CHAT, text=method.text,
            ).as_(bot)
        if isinstance(method, GetFile):
            return File(file_id=method.file_id, file_unique_id="u", file_path="photos/f.jpg")
        if isinstance(method, (AnswerCallbackQuery, SendChatAction)):
            return True
        return True

    async def stream_content(self, url, headers=None, timeout=30, chunk_size=65536,
                             raise_for_status=True) -> AsyncGenerator[bytes, None]:
        yield jpeg()

    async def close(self):
        pass

    def texts(self) -> List[str]:
        return [r.text for r in self.requests if isinstance(r, (SendMessage, EditMessageText))]


@pytest_asyncio.fixture
async def env(tmp_path):
    settings = Settings(_env_file=None, bot_token="123:ABC", database_url=f"sqlite+aiosqlite:///{tmp_path}/b.db",
                        media_dir=str(tmp_path / "media"), background_jobs=False, dish_images=False)
    engine = make_engine(settings.async_database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = make_sessionmaker(engine)
    session = MockSession()
    bot = Bot("123:ABC", session=session)

    def make_dp(provider=None):
        return create_dispatcher(settings, sm, FoodRecognizerChain([provider or FakeAI()]))

    yield bot, session, make_dp, sm
    await engine.dispose()


_upd = itertools.count(1)


def msg_update(text=None, photo=False) -> Update:
    kw = {"text": text} if text else {}
    if photo:
        kw["photo"] = [PhotoSize(file_id="small", file_unique_id="s", width=90, height=90),
                       PhotoSize(file_id="big", file_unique_id="b", width=1280, height=960)]
    return Update(update_id=next(_upd), message=Message(
        message_id=next(_upd), date=datetime.now(timezone.utc), chat=CHAT, from_user=FROM, **kw))


def cb_update(data: str) -> Update:
    return Update(update_id=next(_upd), callback_query=CallbackQuery(
        id=str(next(_upd)), from_user=FROM, chat_instance="ci", data=data,
        message=Message(message_id=5, date=datetime.now(timezone.utc), chat=CHAT, text="x")))


async def all_meals(sm):
    async with sm() as s:
        return list((await s.execute(select(Meal).order_by(Meal.id))).scalars())


# ---------- Yordamchi funksiyalar ----------

def test_parse_grams():
    assert parse_grams("180") == 180
    assert parse_grams("taxminan 250 g") == 250
    assert parse_grams("1,5") == 1.5
    assert parse_grams("abc") is None
    assert parse_grams("0") is None and parse_grams("9999") is None


def test_progress_bar():
    assert progress_bar(1000, 2000) == "▓▓▓▓▓░░░░░"
    assert progress_bar(5000, 2000) == "▓" * 10


# ---------- Suhbat oqimlari ----------

@pytest.mark.asyncio
async def test_start(env):
    bot, session, make_dp, _ = env
    await make_dp().feed_update(bot, msg_update("/start"))
    assert "Salom, <b>Ali</b>" in session.texts()[-1]


@pytest.mark.asyncio
async def test_photo_is_recognized_and_auto_saved(env):
    bot, session, make_dp, sm = env
    await make_dp().feed_update(bot, msg_update(photo=True))

    # Eng katta o'lchamdagi rasm yuklab olingan
    assert [r.file_id for r in session.requests if isinstance(r, GetFile)] == ["big"]
    texts = session.texts()
    assert texts[0].startswith("⏳")
    result = texts[-1]
    assert "Go'shtli somsa" in result and "696 kkal" in result and "Bugun: 717 / 2000" in result

    meals = await all_meals(sm)
    assert [(m.name, m.grams, m.kcal) for m in meals] == [("Go'shtli somsa", 240, 696), ("Pomidor sousi", 60, 21)]

    edit = [r for r in session.requests if isinstance(r, EditMessageText)][-1]
    buttons = [b.callback_data for row in edit.reply_markup.inline_keyboard for b in row]
    assert buttons == [f"edit:{meals[0].id}", f"del:{meals[0].id}", f"edit:{meals[1].id}", f"del:{meals[1].id}"]


@pytest.mark.asyncio
async def test_not_food_and_ai_down(env):
    bot, session, make_dp, sm = env
    await make_dp(FakeAI(reply='{"is_food": false, "items": []}')).feed_update(bot, msg_update(photo=True))
    assert "ovqat topa olmadim" in session.texts()[-1]
    await make_dp(FakeAI(fail=True)).feed_update(bot, msg_update(photo=True))
    assert "AI hozir javob bera olmadi" in session.texts()[-1]
    assert await all_meals(sm) == []


@pytest.mark.asyncio
async def test_edit_grams_flow(env):
    bot, session, make_dp, sm = env
    dp = make_dp()
    await dp.feed_update(bot, msg_update(photo=True))
    somsa = (await all_meals(sm))[0]

    await dp.feed_update(bot, cb_update(f"edit:{somsa.id}"))
    assert "To'g'ri grammni yozing" in session.texts()[-1]

    await dp.feed_update(bot, msg_update("qanaqadir"))
    assert "Faqat son yozing" in session.texts()[-1]

    await dp.feed_update(bot, msg_update("180 g"))
    reply = session.texts()[-1]
    assert "240 g → 180 g" in reply and "522 kkal" in reply
    assert (await all_meals(sm))[0].grams == 180

    # Holat tozalangan: keyingi son grammni o'zgartirmaydi (trenerga savol sifatida ketadi)
    await dp.feed_update(bot, msg_update("500"))
    assert (await all_meals(sm))[0].grams == 180


@pytest.mark.asyncio
async def test_delete_and_today(env):
    bot, session, make_dp, sm = env
    dp = make_dp()
    await dp.feed_update(bot, msg_update(photo=True))
    sauce = (await all_meals(sm))[1]

    await dp.feed_update(bot, cb_update(f"del:{sauce.id}"))
    assert [m.name for m in await all_meals(sm)] == ["Go'shtli somsa"]
    assert "o'chirildi" in session.texts()[-1] and "Bugun: 696 / 2000" in session.texts()[-1]

    # Ikkinchi marta bosish xato bermaydi
    await dp.feed_update(bot, cb_update(f"del:{sauce.id}"))

    await dp.feed_update(bot, msg_update("/bugun"))
    assert "Go'shtli somsa" in session.texts()[-1]


@pytest.mark.asyncio
async def test_cannot_edit_someone_elses_meal(env):
    bot, session, make_dp, sm = env
    async with sm() as s:
        from app.models import User
        s.add(User(id=999, first_name="Boshqa"))
        s.add(Meal(user_id=999, name="Begona", grams=100, kcal_100g=100, kcal=100))
        await s.commit()
    foreign = (await all_meals(sm))[0]
    dp = make_dp()
    await dp.feed_update(bot, cb_update(f"del:{foreign.id}"))
    await dp.feed_update(bot, cb_update(f"edit:{foreign.id}"))
    assert len(await all_meals(sm)) == 1
    alerts = [r for r in session.requests if isinstance(r, AnswerCallbackQuery)]
    assert alerts and all("topilmadi" in (a.text or "") or "o'chirilgan" in (a.text or "") for a in alerts)


@pytest.mark.asyncio
async def test_goal_command(env):
    bot, session, make_dp, _ = env
    dp = make_dp()
    await dp.feed_update(bot, msg_update("/maqsad"))
    assert "2000 kkal" in session.texts()[-1]
    await dp.feed_update(bot, msg_update("/maqsad 2500"))
    assert "2500 kkal" in session.texts()[-1]
    await dp.feed_update(bot, msg_update("/maqsad 50"))
    assert "500 dan 10000" in session.texts()[-1]


# ---------- Ratsion ----------

@pytest.mark.asyncio
async def test_plan_command_flow(env):
    from app.models import User
    from tests.test_plan import PlanAI

    bot, session, make_dp, sm = env
    dp = make_dp(PlanAI())

    # Profil to'ldirilmagan
    await dp.feed_update(bot, msg_update("/ratsion"))
    assert "profilingizni to'ldiring" in session.texts()[-1]

    async with sm() as s:
        u = await s.get(User, USER_ID)
        u.onboarded_at = datetime.now(timezone.utc)
        u.sex, u.birth_year, u.height_cm, u.weight_kg = "male", 1998, 180, 90
        u.goal, u.target_weight_kg, u.activity, u.daily_kcal_goal = "lose", 80, "medium", 2300
        await s.commit()

    await dp.feed_update(bot, msg_update("/ratsion"))
    text = session.texts()[-1]
    assert "Bugungi ratsion" in text and "Nonushta" in text and "Kechki ovqat" in text
    kb = [r for r in session.requests if isinstance(r, EditMessageText)][-1].reply_markup
    data = [b.callback_data for row in kb.inline_keyboard for b in row]
    assert "plan_eat:0" in data and "plan_regen" in data

    await dp.feed_update(bot, cb_update("plan_eat:0"))
    assert "Bugun:" in session.texts()[-1]
    meals = await all_meals(sm)
    assert meals and all(m.source == "plan" for m in meals)


@pytest.mark.asyncio
async def test_free_text_goes_to_trainer(env):
    from tests.test_trainer import TrainerAI

    bot, session, make_dp, _ = env
    dp = make_dp(TrainerAI())
    await dp.feed_update(bot, msg_update("Qanday qilib tezroq ozaman?"))
    reply = session.texts()[-1]
    assert "<b>Yaxshi savol!</b>" in reply and "• Ko'proq oqsil" in reply
    assert any(isinstance(r, SendChatAction) for r in session.requests)

    await dp.feed_update(bot, msg_update("/trener"))
    assert "AI trener" in session.texts()[-1]
