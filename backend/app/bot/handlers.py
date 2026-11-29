from __future__ import annotations

import logging
import re
from html import escape
from typing import Optional

from aiogram import Bot, F, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.types import User as TgUser
from sqlalchemy.ext.asyncio import async_sessionmaker

from ..ai import FoodRecognizerChain
from ..config import Settings
from ..models import User
from ..services import (
    AIUnavailable,
    ChatLimitReached,
    ask_trainer,
    BadImage,
    LimitReached,
    NotOnboarded,
    NoVariantsLeft,
    TooLarge,
    delete_meal,
    eat_plan_meal,
    get_today_plan,
    get_or_create_user,
    get_own_meal,
    recognize_and_save,
    today_meals,
    totals_of,
    update_meal_grams,
)
from ..telegram_auth import TelegramUser
from ..timeutil import user_tz
from ..trainer import to_telegram_html
from . import texts

log = logging.getLogger(__name__)

GRAMS_RE = re.compile(r"(\d+(?:[.,]\d+)?)")


class EditGrams(StatesGroup):
    waiting = State()


def _tg(u: TgUser) -> TelegramUser:
    return TelegramUser(id=u.id, first_name=u.first_name or "", username=u.username, language_code=u.language_code)


async def _user(session, from_user: TgUser, settings: Settings) -> User:
    return await get_or_create_user(session, _tg(from_user), settings)


def parse_number(text: str, lo: float, hi: float) -> Optional[float]:
    m = GRAMS_RE.search(text or "")
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    return value if lo <= value <= hi else None


def parse_grams(text: str) -> Optional[float]:
    return parse_number(text, 1, 5000)


async def _send_today(target: Message, session, user: User, settings: Settings, header: Optional[str] = None,
                      edit: bool = False) -> None:
    meals = await today_meals(session, user)
    text = texts.today_text(meals, totals_of(meals), user.daily_kcal_goal, user_tz(user.timezone), header)
    kb = texts.meals_keyboard(meals, settings.webapp_url)
    if edit:
        await target.edit_text(text, reply_markup=kb)
    else:
        await target.answer(text, reply_markup=kb)


# ---------- Buyruqlar ----------

async def cmd_start(message: Message, state: FSMContext, sessionmaker: async_sessionmaker, settings: Settings):
    await state.clear()
    async with sessionmaker() as session:
        user = await _user(session, message.from_user, settings)
    await message.answer(
        texts.WELCOME.format(name=escape(user.first_name or "do'stim", quote=False))
        + (texts.ONBOARD_HINT if user.onboarded_at is None and settings.webapp_url else ""),
        reply_markup=texts.start_keyboard(settings.webapp_url),
    )


async def cmd_help(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(texts.HELP)


async def cmd_today(message: Message, state: FSMContext, sessionmaker: async_sessionmaker, settings: Settings):
    await state.clear()
    async with sessionmaker() as session:
        user = await _user(session, message.from_user, settings)
        await _send_today(message, session, user, settings)


async def cmd_goal(message: Message, command: CommandObject, state: FSMContext,
                   sessionmaker: async_sessionmaker, settings: Settings):
    await state.clear()
    async with sessionmaker() as session:
        user = await _user(session, message.from_user, settings)
        value = parse_number(command.args or "", 500, 10000)
        if command.args is None:
            await message.answer(
                f"🎯 Kunlik maqsadingiz: <b>{user.daily_kcal_goal} kkal</b>\n\n"
                "O'zgartirish uchun: <code>/maqsad 2200</code>"
            )
            return
        if value is None:
            await message.answer("Maqsad 500 dan 10000 kkal gacha bo'lishi kerak. Masalan: <code>/maqsad 2200</code>")
            return
        user.daily_kcal_goal = int(value)
        await session.commit()
        await message.answer(f"✅ Yangi kunlik maqsad: <b>{user.daily_kcal_goal} kkal</b>")


# ---------- Rasm ----------

async def _handle_image(message: Message, bot: Bot, file_id_obj, state: FSMContext,
                        sessionmaker: async_sessionmaker, chain: FoodRecognizerChain, settings: Settings,
                        images=None):
    await state.clear()
    status_msg = await message.answer(texts.ANALYZING)
    await bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    buf = await bot.download(file_id_obj)
    raw = buf.read() if buf else b""

    async with sessionmaker() as session:
        user = await _user(session, message.from_user, settings)
        try:
            rr = await recognize_and_save(session, chain, settings, user, raw,
                                          store=images.store if images is not None else None)
        except (LimitReached, AIUnavailable) as e:
            await status_msg.edit_text(f"⚠️ {e}")
            return
        except (BadImage, TooLarge) as e:
            await status_msg.edit_text(f"⚠️ {e}. Boshqa rasm yuboring.")
            return
        except Exception:
            log.exception("Rasmni qayta ishlashda xato")
            await status_msg.edit_text("⚠️ Kutilmagan xato yuz berdi. Qayta urinib ko'ring.")
            return

        if not rr.saved:
            await status_msg.edit_text(texts.NOT_FOOD)
            return
        await status_msg.edit_text(
            texts.recognition_text(rr.saved, rr.today_totals, user.daily_kcal_goal, rr.remaining_today),
            reply_markup=texts.meals_keyboard(rr.saved, settings.webapp_url),
        )


async def on_photo(message: Message, bot: Bot, state: FSMContext, sessionmaker: async_sessionmaker,
                   chain: FoodRecognizerChain, settings: Settings, images=None):
    await _handle_image(message, bot, message.photo[-1], state, sessionmaker, chain, settings, images)


async def on_image_document(message: Message, bot: Bot, state: FSMContext, sessionmaker: async_sessionmaker,
                            chain: FoodRecognizerChain, settings: Settings, images=None):
    if (message.document.file_size or 0) > settings.max_upload_mb * 1024 * 1024:
        await message.answer("⚠️ Rasm juda katta. Oddiy rasm sifatida yuboring.")
        return
    await _handle_image(message, bot, message.document, state, sessionmaker, chain, settings, images)


# ---------- Tahrirlash / o'chirish ----------

def _meal_id(data: str) -> Optional[int]:
    try:
        return int(data.split(":", 1)[1])
    except (IndexError, ValueError):
        return None


async def cb_edit(callback: CallbackQuery, state: FSMContext, sessionmaker: async_sessionmaker):
    meal_id = _meal_id(callback.data)
    async with sessionmaker() as session:
        meal = await get_own_meal(session, meal_id, callback.from_user.id) if meal_id else None
    if meal is None:
        await callback.answer("Bu yozuv topilmadi (o'chirilgan bo'lishi mumkin)", show_alert=True)
        return
    await state.set_state(EditGrams.waiting)
    await state.update_data(meal_id=meal.id)
    await callback.answer()
    await callback.message.answer(
        f"✏️ <b>{escape(meal.name, quote=False)}</b> — hozir {texts.fmt_num(meal.grams)} g.\n\n"
        "To'g'ri grammni yozing (masalan <code>180</code>):"
    )


async def on_new_grams(message: Message, state: FSMContext, sessionmaker: async_sessionmaker, settings: Settings):
    grams = parse_grams(message.text)
    if grams is None:
        await message.answer("Faqat son yozing, 1 dan 5000 gacha. Masalan: <code>180</code>")
        return
    data = await state.get_data()
    await state.clear()
    async with sessionmaker() as session:
        user = await _user(session, message.from_user, settings)
        meal = await get_own_meal(session, data.get("meal_id", 0), user.id)
        if meal is None:
            await message.answer("Bu yozuv topilmadi (o'chirilgan bo'lishi mumkin).")
            return
        old = meal.grams
        await update_meal_grams(session, meal, grams)
        header = (
            f"✅ <b>{escape(meal.name, quote=False)}</b>: {texts.fmt_num(old)} g → {texts.fmt_num(grams)} g "
            f"= <b>{texts.fmt_num(meal.kcal)} kkal</b>"
        )
        await _send_today(message, session, user, settings, header=header)


async def cb_delete(callback: CallbackQuery, sessionmaker: async_sessionmaker, settings: Settings):
    meal_id = _meal_id(callback.data)
    async with sessionmaker() as session:
        user = await _user(session, callback.from_user, settings)
        meal = await get_own_meal(session, meal_id, user.id) if meal_id else None
        if meal is None:
            await callback.answer("Allaqachon o'chirilgan")
            return
        name = meal.name
        await delete_meal(session, meal)
        await callback.answer(f"🗑 O'chirildi: {name}")
        await _send_today(callback.message, session, user, settings,
                          header=f"🗑 <b>{escape(name, quote=False)}</b> o'chirildi", edit=True)


# ---------- Ratsion ----------

async def _show_plan(target: Message, session, chain, user: User, settings: Settings,
                     regenerate: bool = False, edit: bool = False, images=None) -> None:
    status_msg = target if edit else await target.answer(texts.PLAN_BUILDING)
    if edit:
        await status_msg.edit_text(texts.PLAN_BUILDING)
    try:
        plan = await get_today_plan(session, chain, user, regenerate=regenerate, images=images)
    except (NotOnboarded, NoVariantsLeft, AIUnavailable) as e:
        await status_msg.edit_text(f"⚠️ {e}", reply_markup=texts.start_keyboard(settings.webapp_url))
        return
    await status_msg.edit_text(texts.plan_text(plan), reply_markup=texts.plan_keyboard(plan, settings.webapp_url))


async def cmd_plan(message: Message, state: FSMContext, sessionmaker: async_sessionmaker,
                   chain: FoodRecognizerChain, settings: Settings, images=None):
    await state.clear()
    async with sessionmaker() as session:
        user = await _user(session, message.from_user, settings)
        await _show_plan(message, session, chain, user, settings, images=images)


async def cb_plan_regen(callback: CallbackQuery, sessionmaker: async_sessionmaker,
                        chain: FoodRecognizerChain, settings: Settings, images=None):
    await callback.answer("Yangi variant tuzilmoqda…")
    async with sessionmaker() as session:
        user = await _user(session, callback.from_user, settings)
        await _show_plan(callback.message, session, chain, user, settings, regenerate=True, edit=True,
                         images=images)


async def cb_plan_eat(callback: CallbackQuery, sessionmaker: async_sessionmaker, settings: Settings, images=None):
    index = _meal_id(callback.data)
    async with sessionmaker() as session:
        user = await _user(session, callback.from_user, settings)
        try:
            plan, added = await eat_plan_meal(session, user, index if index is not None else -1, images=images)
        except LookupError:
            await callback.answer("Bu ratsion eskirgan — /ratsion ni qayta bosing", show_alert=True)
            return
        meals = await today_meals(session, user)
        totals = totals_of(meals)
        kcal = sum(m.kcal for m in added)
        await callback.answer(f"✅ +{texts.fmt_num(kcal)} kkal qo'shildi" if added else "Allaqachon qo'shilgan")
        await callback.message.edit_text(texts.plan_text(plan), reply_markup=texts.plan_keyboard(plan, settings.webapp_url))
        if added:
            await callback.message.answer(texts.today_block(totals, user.daily_kcal_goal))


# ---------- AI trener ----------

async def cmd_trainer(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(texts.TRAINER_INTRO)


async def on_trainer_text(message: Message, bot: Bot, sessionmaker: async_sessionmaker,
                          chain: FoodRecognizerChain, settings: Settings):
    """Buyruq bo'lmagan har qanday matn — AI trenerga savol."""
    await bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    async with sessionmaker() as session:
        user = await _user(session, message.from_user, settings)
        try:
            _, reply = await ask_trainer(session, chain, user, message.text)
        except (ChatLimitReached, AIUnavailable) as e:
            await message.answer(f"⚠️ {e}")
            return
    html = to_telegram_html(reply.content)
    for i in range(0, len(html), 4000):  # Telegram xabar chegarasi 4096 belgi
        await message.answer(html[i:i + 4000])


# ---------- Qolgan hamma narsa ----------

async def fallback(message: Message):
    await message.answer(texts.HINT)


# ---------- Kun yakuni hisoboti ----------

async def cmd_summary(message: Message, state: FSMContext, sessionmaker: async_sessionmaker, settings: Settings):
    from ..summary import build_summary

    await state.clear()
    async with sessionmaker() as session:
        user = await _user(session, message.from_user, settings)
        text, _, _ = await build_summary(session, user)
        await message.answer(text, reply_markup=texts.summary_keyboard(settings.webapp_url, user.summary_enabled))


async def cb_summary_toggle(callback: CallbackQuery, sessionmaker: async_sessionmaker, settings: Settings):
    enable = callback.data == "sum_on"
    async with sessionmaker() as session:
        user = await _user(session, callback.from_user, settings)
        user.summary_enabled = enable
        await session.commit()
    await callback.answer(texts.SUMMARY_ON if enable else texts.SUMMARY_OFF, show_alert=False)
    try:
        await callback.message.edit_reply_markup(reply_markup=texts.summary_keyboard(settings.webapp_url, enable))
    except Exception:
        pass
    if not enable:
        await callback.message.answer(texts.SUMMARY_OFF)


async def cb_water(callback: CallbackQuery, sessionmaker: async_sessionmaker, settings: Settings):
    """Suv eslatmasi tugmalari: +250 ml ichdim / eslatmani o'chirish."""
    from ..tracking import add_water

    async with sessionmaker() as session:
        user = await _user(session, callback.from_user, settings)
        if callback.data == "water_off":
            user.water_reminder = False
            await session.commit()
            await callback.answer("Suv eslatmasi o'chirildi. Ilovadagi «Suv» oynasidan qayta yoqish mumkin.",
                                  show_alert=True)
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            return
        w = await add_water(session, user, 250)
    await callback.answer(f"💧 +250 ml. Bugun: {w.ml / 1000:g} / {w.goal_ml / 1000:g} L")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


def build_router() -> Router:
    """Har bir Dispatcher uchun yangi router (aiogram router'ni faqat bitta joyga ulash mumkin)."""
    router = Router(name="kaloriya")
    router.message.register(cmd_start, CommandStart())
    router.message.register(cmd_help, Command("yordam", "help"))
    router.message.register(cmd_today, Command("bugun", "today"))
    router.message.register(cmd_goal, Command("maqsad", "goal"))
    router.message.register(cmd_plan, Command("ratsion", "plan", "menu"))
    router.message.register(cmd_trainer, Command("trener", "trainer", "coach"))
    router.message.register(cmd_summary, Command("hisobot", "summary", "yakun"))
    router.message.register(on_photo, F.photo)
    router.message.register(on_image_document, F.document.mime_type.startswith("image/"))
    router.callback_query.register(cb_edit, F.data.startswith("edit:"))
    router.message.register(on_new_grams, EditGrams.waiting, F.text & ~F.text.startswith("/"))
    router.callback_query.register(cb_delete, F.data.startswith("del:"))
    router.callback_query.register(cb_plan_regen, F.data == "plan_regen")
    router.callback_query.register(cb_plan_eat, F.data.startswith("plan_eat:"))
    router.callback_query.register(cb_summary_toggle, F.data.in_({"sum_on", "sum_off"}))
    router.callback_query.register(cb_water, F.data.in_({"water_250", "water_off"}))
    router.message.register(on_trainer_text, F.text & ~F.text.startswith("/"))
    router.message.register(fallback)
    return router
