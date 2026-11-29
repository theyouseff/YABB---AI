from __future__ import annotations

import asyncio
import hmac
import logging
from contextlib import asynccontextmanager
from typing import Optional, Set

from fastapi import FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware

from .ai import FoodRecognizerChain, build_chain, make_http_client
from .api import api_router
from .config import Settings, get_settings
from .db import make_engine, make_sessionmaker
from .dish_images import DishImageWorker
from .scheduler import PlanScheduler
from .storage import MediaStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("kaloriya")

WEBHOOK_PATH = "/tg/webhook"


async def _start_bot(app: FastAPI, settings: Settings) -> None:
    from aiogram.types import Update  # noqa: F401  (aiogram faqat bot yoqilganda yuklanadi)

    from .bot import configure_bot, create_bot, create_dispatcher

    bot = create_bot(settings)
    dp = create_dispatcher(settings, app.state.sessionmaker, app.state.chain, app.state.images)
    app.state.bot, app.state.dp = bot, dp
    await configure_bot(bot, settings)

    if settings.bot_mode == "polling":
        # Lokal rejim: bot Telegram'dan o'zi so'rab turadi (webhook kerak emas)
        await bot.delete_webhook(drop_pending_updates=False)
        app.state.bot_task = asyncio.create_task(
            dp.start_polling(bot, handle_signals=False, close_bot_session=False)
        )
        log.info("Bot polling rejimida ishga tushdi")
    elif settings.bot_mode == "webhook":
        if not settings.public_base_url.startswith("https://"):
            raise RuntimeError("BOT_MODE=webhook uchun WEBHOOK_BASE_URL https:// bilan boshlanishi kerak")
        url = settings.public_base_url + WEBHOOK_PATH
        await bot.set_webhook(
            url,
            secret_token=settings.webhook_secret_token,
            allowed_updates=dp.resolve_used_update_types(),
        )
        log.info("Bot webhook o'rnatildi: %s", url)


async def _stop_bot(app: FastAPI) -> None:
    bot = getattr(app.state, "bot", None)
    if bot is None:
        return
    task = getattr(app.state, "bot_task", None)
    if task is not None:
        try:
            await app.state.dp.stop_polling()
        except RuntimeError:
            pass
        task.cancel()
    for t in list(app.state.webhook_tasks):
        t.cancel()
    await bot.session.close()


async def _load_barcode_seed(sessionmaker) -> None:
    from .barcode_seed import load_seed
    try:
        await load_seed(sessionmaker)
    except Exception:
        log.exception("Shtrix kod bazasini yuklab bo'lmadi")


def create_app(settings: Optional[Settings] = None, chain: Optional[FoodRecognizerChain] = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = make_engine(settings.async_database_url)
        app.state.settings = settings
        app.state.engine = engine
        app.state.sessionmaker = make_sessionmaker(engine)
        app.state.webhook_tasks: Set[asyncio.Task] = set()
        http = make_http_client(settings)
        app.state.http = http  # tashqi API'lar (Open Food Facts va h.k.)
        app.state.chain = chain or build_chain(settings, http)
        # Foydalanuvchi kutib turgan ratsion so'rovlari uchun — yengil (tez) modellar birinchi
        app.state.fast_chain = app.state.chain.prefer(settings.fast_plan_model_list)
        log.info("AI zanjiri: %s", [p.name for p in app.state.chain.providers] or "BO'SH!")

        app.state.store = MediaStore(settings.media_path, app.state.sessionmaker, use_db=settings.media_in_db)
        await app.state.store.start()
        app.state.images = DishImageWorker(
            app.state.store, http, settings.pexels_api_key,
            enabled=settings.dish_images and settings.background_jobs, chain=app.state.fast_chain,
        )
        app.state.scheduler = PlanScheduler(app.state.sessionmaker, app.state.chain, app.state.images,
                                           interval_seconds=settings.plan_check_minutes * 60)
        if settings.background_jobs:
            app.state.images.start()
            app.state.scheduler.start()
            app.state.keepalive = None
            if settings.keepalive_minutes > 0 and settings.public_base_url and not settings.is_dev:
                from .keepalive import KeepAlive

                app.state.keepalive = KeepAlive(settings.public_base_url, settings.keepalive_minutes * 60, http)
                app.state.keepalive.start()
            # Tayyor shtrix kod bazasi (Open Food Facts) — fonda, server javob berishini kutdirmaydi
            app.state.seed_task = asyncio.create_task(_load_barcode_seed(app.state.sessionmaker))
            log.info("Fon vazifalari ishga tushdi (rasm manbasi: %s)",
                     "Pexels + Openverse + Wikimedia" if settings.pexels_api_key else "Openverse + Wikimedia")
        if settings.bot_mode in ("polling", "webhook") and settings.bot_token:
            try:
                await _start_bot(app, settings)
            except Exception:
                # Bot sozlanmasa ham API va Mini App ishlayversin — xato logda ko'rinadi
                log.exception("Telegram botni ishga tushirib bo'lmadi")
        app.state.summary = None
        if settings.background_jobs and getattr(app.state, "bot", None) is not None:
            from .summary import SummaryScheduler

            app.state.summary = SummaryScheduler(app.state.sessionmaker, app.state.bot, settings.summary_at,
                                                 settings.webapp_url)
            app.state.summary.start()
            from .reminders import WaterReminderScheduler

            app.state.water_reminders = WaterReminderScheduler(app.state.sessionmaker, app.state.bot, settings.webapp_url)
            app.state.water_reminders.start()
        try:
            yield
        finally:
            if getattr(app.state, "summary", None) is not None:
                await app.state.summary.stop()
            if getattr(app.state, "water_reminders", None) is not None:
                await app.state.water_reminders.stop()
            if getattr(app.state, "keepalive", None) is not None:
                await app.state.keepalive.stop()
            await _stop_bot(app)
            await app.state.scheduler.stop()
            await app.state.images.stop()
            await http.aclose()
            await engine.dispose()

    app = FastAPI(
        title="Kaloriya AI",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.is_dev else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.is_dev else None,
    )
    from .security import RateLimiter, SecurityMiddleware

    app.state.limiter = RateLimiter()
    app.add_middleware(SecurityMiddleware, max_body_bytes=(settings.max_upload_mb + 1) * 1024 * 1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        max_age=600,
    )
    app.include_router(api_router)

    @app.get("/api/health", tags=["tizim"])
    async def health():
        ka = getattr(app.state, "keepalive", None)
        if ka is None:
            return {"ok": True}
        # Uyg'oq tutish ishlayotganini tashqaridan ko'rish uchun (faqat sonlar, maxfiy narsa yo'q)
        return {"ok": True, "keepalive": {"every_min": int(ka.interval // 60), "pings_ok": ka.ok, "pings_failed": ka.failed}}

    @app.post(WEBHOOK_PATH, include_in_schema=False)
    async def telegram_webhook(
        request: Request,
        x_telegram_bot_api_secret_token: Optional[str] = Header(default=None),
    ):
        if settings.bot_mode != "webhook" or getattr(request.app.state, "bot", None) is None:
            raise HTTPException(404)
        if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
            x_telegram_bot_api_secret_token, settings.webhook_secret_token
        ):
            raise HTTPException(403)

        from aiogram.types import Update

        bot, dp = request.app.state.bot, request.app.state.dp
        update = Update.model_validate(await request.json(), context={"bot": bot})
        # AI 5-25 soniya ishlashi mumkin — Telegram'ga darhol javob qaytarib, fonda ishlaymiz
        task = asyncio.create_task(dp.feed_update(bot, update))
        request.app.state.webhook_tasks.add(task)
        task.add_done_callback(request.app.state.webhook_tasks.discard)
        return {"ok": True}

    # Rasmlar (ovqat rasmlari, ratsion taomlari) — diskdan yoki bazadan
    @app.get("/media/{rel:path}", include_in_schema=False)
    async def media(rel: str, request: Request):
        data = await request.app.state.store.read(rel)
        if data is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Rasm topilmadi")
        # Nomi o'zgarmaydi (uuid / xesh) — uzoq keshlash mumkin
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=2592000, immutable"})

    from fastapi.staticfiles import StaticFiles

    # Mini App (frontend/dist) — API bilan bitta manzildan tarqatiladi. Eng oxirida ulanadi,
    # aks holda /api yo'llarini "yutib" yuboradi.
    dist = settings.frontend_dist_path
    if (dist / "index.html").exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="miniapp")
        log.info("Mini App tarqatilmoqda: %s", dist)

    return app


app = create_app()
