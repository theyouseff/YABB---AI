from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, MenuButtonCommands, MenuButtonWebApp, WebAppInfo
from sqlalchemy.ext.asyncio import async_sessionmaker

from ..ai import FoodRecognizerChain
from ..config import Settings
from .handlers import build_router

log = logging.getLogger(__name__)

COMMANDS = [
    BotCommand(command="bugun", description="Bugun nima yedim va jami kaloriya"),
    BotCommand(command="ratsion", description="Bugungi ovqatlanish rejasi"),
    BotCommand(command="hisobot", description="Kun yakuni: oqsil, yog', uglevod"),
    BotCommand(command="trener", description="AI trenerdan maslahat so'rash"),
    BotCommand(command="maqsad", description="Kunlik kaloriya maqsadi"),
    BotCommand(command="yordam", description="Yordam"),
    BotCommand(command="start", description="Boshlash"),
]


def create_bot(settings: Settings, **kwargs) -> Bot:
    return Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML), **kwargs)


def create_dispatcher(settings: Settings, sessionmaker: async_sessionmaker, chain: FoodRecognizerChain,
                      images=None) -> Dispatcher:
    # Bu qiymatlar har bir handler'ga nomi bo'yicha argument sifatida uzatiladi
    dp = Dispatcher(storage=MemoryStorage(), settings=settings, sessionmaker=sessionmaker, chain=chain,
                    images=images)
    dp.include_router(build_router())
    return dp


async def configure_bot(bot: Bot, settings: Settings) -> None:
    """Buyruqlar menyusi va pastki chap "Ilova" tugmasini sozlaydi."""
    try:
        await bot.set_my_commands(COMMANDS)
        if settings.webapp_url:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="Ilova", web_app=WebAppInfo(url=settings.webapp_url))
            )
        else:
            await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    except Exception:
        log.exception("Bot menyusini sozlab bo'lmadi")
