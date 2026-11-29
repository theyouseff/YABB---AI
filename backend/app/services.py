"""API va bot birgalikda ishlatadigan biznes-mantiq."""
from __future__ import annotations

import asyncio
import logging
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .ai import AllProvidersFailed, FoodRecognizerChain, FoodResult
from .config import Settings
from .db import utcnow
from .dish_images import DishImageWorker
from .calibration import factors as calibration_factors
from .food_db import refine
from .images import BadImage, prepare_image
from .media import dish_rel, meal_photo_bytes, media_url, new_meal_rel
from .mealplan import plan_system_prompt
from .mealplan import MEAL_LABEL, DayMenu, PlanItem, PlanMeal, build_user_prompt, fit_to_target, item_per_100g, parse_menu, plan_out
from .models import AILog, ChatMessage, FavoriteDish, Meal, MealPlan, User
from .schemas import Totals
from .telegram_auth import TelegramUser
from .timeutil import day_bounds_utc, local_today, user_tz

log = logging.getLogger(__name__)

__all__ = [
    "AIUnavailable", "MAX_PLAN_VARIANTS", "NotOnboarded", "NoVariantsLeft",
    "ChatLimitReached", "ask_trainer", "chat_history", "clear_chat",
    "dish_image_credit", "dish_image_url", "eat_plan_meal", "enqueue_dish_image", "ensure_today_plan",
    "favorite_ids", "log_dish", "get_today_plan", "reset_today_plan_if_untouched", "BadImage", "LimitReached", "RecognitionResult", "TooLarge",
    "delete_meal", "get_or_create_user", "get_own_meal", "meals_between",
    "recognize_and_save", "today_meals", "totals_of", "update_meal_grams", "used_today",
]


class LimitReached(Exception):
    def __init__(self, limit: int):
        super().__init__(f"Kunlik limit tugadi ({limit} ta rasm). Ovqatni qo'lda qo'shishingiz mumkin.")
        self.limit = limit


class TooLarge(Exception):
    pass


class NotOnboarded(Exception):
    def __init__(self):
        super().__init__("Avval profilingizni to'ldiring — ratsion bo'y, vazn va maqsadingizga qarab tuziladi.")


class NoVariantsLeft(Exception):
    def __init__(self):
        super().__init__("Bugun uchun boshqa variantlar tugadi. Ertaga yangi ratsion tuziladi.")


class AIUnavailable(Exception):
    def __init__(self):
        super().__init__("AI hozir javob bera olmadi. Birozdan keyin qayta urinib ko'ring.")


# ---------- Foydalanuvchi ----------

async def get_or_create_user(session: AsyncSession, tg: TelegramUser, settings: Settings) -> User:
    user = await session.get(User, tg.id)
    if user is None:
        lang = (tg.language_code or "uz")[:2]
        user = User(
            id=tg.id,
            first_name=tg.first_name,
            username=tg.username,
            language=lang if lang in ("uz", "ru", "en") else "uz",
            timezone=settings.default_timezone,
        )
        session.add(user)
        await session.commit()
    elif tg.first_name != "Dev":
        changed = False
        if user.username != tg.username:
            user.username, changed = tg.username, True
        # Anketada ism kiritilgan bo'lsa, uni Telegram'dagi ism bilan almashtirmaymiz
        if user.onboarded_at is None and user.first_name != tg.first_name:
            user.first_name, changed = tg.first_name, True
        if changed:
            await session.commit()
    return user


# ---------- Ovqatlar ----------

def totals_of(meals) -> Totals:
    t = {"kcal": 0.0, "protein": 0.0, "fat": 0.0, "carbs": 0.0}
    for m in meals:
        t["kcal"] += m.kcal
        t["protein"] += m.protein
        t["fat"] += m.fat
        t["carbs"] += m.carbs
    return Totals(**{k: round(v, 1) for k, v in t.items()})


async def meals_between(session: AsyncSession, user_id: int, start: datetime, end: datetime) -> List[Meal]:
    q = (
        select(Meal)
        .where(Meal.user_id == user_id, Meal.eaten_at >= start, Meal.eaten_at < end)
        .order_by(Meal.eaten_at, Meal.id)
    )
    return list((await session.execute(q)).scalars())


async def today_meals(session: AsyncSession, user: User) -> List[Meal]:
    tz = user_tz(user.timezone)
    start, end = day_bounds_utc(local_today(tz), tz)
    return await meals_between(session, user.id, start, end)


async def get_own_meal(session: AsyncSession, meal_id: int, user_id: int) -> Optional[Meal]:
    meal = await session.get(Meal, meal_id)
    if meal is None or meal.user_id != user_id:
        return None
    return meal


async def update_meal_grams(session: AsyncSession, meal: Meal, grams: float) -> Meal:
    meal.grams = grams
    meal.recalc()
    await session.commit()
    return meal


async def delete_meal(session: AsyncSession, meal: Meal) -> None:
    await session.delete(meal)
    await session.commit()


# ---------- AI tanish + avtomatik saqlash ----------

async def used_today(session: AsyncSession, user_id: int) -> int:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    q = select(func.count()).select_from(AILog).where(
        AILog.user_id == user_id, AILog.ok.is_(True), AILog.kind == "recognize", AILog.created_at >= since
    )
    return (await session.execute(q)).scalar_one()


@dataclass
class RecognitionResult:
    result: FoodResult
    saved: List[Meal]
    today: List[Meal]
    remaining_today: int
    photo: Optional[str] = None  # saqlangan rasm (meals/<uuid>.jpg) — tasdiqlab saqlashda ishlatiladi

    @property
    def today_totals(self) -> Totals:
        return totals_of(self.today)


def _save_items(session: AsyncSession, user: User, result: FoodResult, photo: Optional[str]) -> List[Meal]:
    """AI topgan ovqatlarni bugungi ro'yxatga yozadi (commit qilinmaydi)."""
    eaten_at, saved = utcnow(), []
    for it in result.items:
        meal = Meal(
            user_id=user.id, name=it.name[:200], grams=round(it.estimated_grams or 100),
            kcal_100g=it.kcal_100g, protein_100g=it.protein_100g,
            fat_100g=it.fat_100g, carbs_100g=it.carbs_100g,
            source="ai", ai_provider=result.provider, eaten_at=eaten_at, photo=photo,
        )
        meal.recalc()
        session.add(meal)
        saved.append(meal)
    return saved


async def recognize_text_and_save(
    session: AsyncSession, chain: FoodRecognizerChain, settings: Settings, user: User, text: str,
) -> RecognitionResult:
    """"Yozish": ovqatni so'z bilan yozadi (masalan "2 ta somsa, 1 piyola choy") — AI kaloriya va BJU ni
    hisoblaydi, natija rasm orqali qo'shilgandagidek bugungi ro'yxatga avtomatik yoziladi."""
    from .ai.base import parse_food_json
    from .ai.prompt import TEXT_SYSTEM_PROMPT

    used = await used_today(session, user.id)
    if used >= settings.daily_ai_limit:
        raise LimitReached(settings.daily_ai_limit)
    text = " ".join((text or "").split())[:500]
    try:
        out = await chain.generate(TEXT_SYSTEM_PROMPT, text, lambda t: parse_food_json(t, "ai"),
                                   temperature=0.2, timeout_seconds=40)
        attempts = out.attempts
    except AllProvidersFailed as e:
        out, attempts = None, e.attempts
    for a in attempts:
        session.add(AILog(user_id=user.id, provider=a.provider, model=a.model, ok=a.ok,
                          latency_ms=a.latency_ms, error=(a.error or None) and a.error[:1000]))
    if out is None:
        await session.commit()
        raise AIUnavailable()
    result = refine(out.value)
    result.provider, result.model = out.provider, out.model
    saved = _save_items(session, user, result, None) if result.is_food and result.items else []
    await session.commit()
    return RecognitionResult(
        result=result, saved=saved, today=await today_meals(session, user),
        remaining_today=max(0, settings.daily_ai_limit - used - 1),
    )


async def apply_calibration(session: AsyncSession, user_id: int, result: FoodResult) -> None:
    """AI gramm taxminini foydalanuvchi oldingi tuzatishlariga moslaydi (xom taxmin ai_grams da qoladi)."""
    found = await calibration_factors(session, user_id, [i.ref for i in result.items if i.ref])
    for item in result.items:
        item.ai_grams = item.estimated_grams
        k = found.get(item.ref or "")
        if k and item.estimated_grams and abs(k - 1) >= 0.05:
            item.estimated_grams = round(item.estimated_grams * k)
            item.calibrated = True


async def recognize_and_save(
    session: AsyncSession,
    chain: FoodRecognizerChain,
    settings: Settings,
    user: User,
    raw: bytes,
    auto_save: bool = True,
    store=None,  # storage.MediaStore — rasmni "Bugun" sahifasi uchun saqlash
    hint: Optional[str] = None,  # foydalanuvchi izohi: "bu chuchvara", "15 ta", "yog'siz"
) -> RecognitionResult:
    used = await used_today(session, user.id)
    if used >= settings.daily_ai_limit:
        raise LimitReached(settings.daily_ai_limit)
    if len(raw) > settings.max_upload_mb * 1024 * 1024:
        raise TooLarge("Rasm juda katta")

    # Pillow sinxron — event loop'ni to'xtatmaslik uchun alohida thread'da
    image, mime = await asyncio.to_thread(prepare_image, raw)

    try:
        outcome = await chain.recognize(image, mime, hint)
        attempts = outcome.attempts
    except AllProvidersFailed as e:
        outcome, attempts = None, e.attempts

    for a in attempts:
        session.add(AILog(
            user_id=user.id, provider=a.provider, model=a.model,
            ok=a.ok, latency_ms=a.latency_ms, error=(a.error or None) and a.error[:1000],
        ))
    if outcome is None:
        await session.commit()
        raise AIUnavailable()

    result = refine(outcome.result)  # jadval qiymatlari + BJU/kkal mosligi
    await apply_calibration(session, user.id, result)  # foydalanuvchining odatiy porsiyasi
    saved: List[Meal] = []
    photo = None
    if result.is_food and result.items:
        # Rasm "Bugun" sahifasida ko'rinishi uchun saqlanadi (bitta rasmdagi hamma ovqatlar uchun bitta fayl).
        # auto_save=false bo'lsa ham — foydalanuvchi grammni tasdiqlagach ovqat shu rasm bilan yoziladi.
        if store is not None:
            try:
                photo = new_meal_rel()
                await store.put(photo, await asyncio.to_thread(meal_photo_bytes, image))
            except Exception:
                log.exception("Ovqat rasmini saqlab bo'lmadi")
                photo = None
        if auto_save:
            saved = _save_items(session, user, result, photo)
    await session.commit()

    return RecognitionResult(
        result=result,
        saved=saved,
        today=await today_meals(session, user),
        remaining_today=max(0, settings.daily_ai_limit - used - 1),
        photo=photo,
    )


# ---------- Kunlik ratsion ----------

MAX_PLAN_VARIANTS = 3  # kuniga necha marta "boshqa variant" so'rash mumkin
PLAN_TIMEOUT = 60.0
_plan_locks: Dict[int, asyncio.Lock] = {}


def _lock_for(user_id: int) -> asyncio.Lock:
    # Bir foydalanuvchi bir vaqtda ikki marta ratsion tuzdirmasin (ikki marta bosish va h.k.)
    return _plan_locks.setdefault(user_id, asyncio.Lock())


async def _recent_dishes(session: AsyncSession, user_id: int, before: date, days: int = 7) -> List[str]:
    q = select(MealPlan.menu_json).where(
        MealPlan.user_id == user_id, MealPlan.day < before, MealPlan.day >= before - timedelta(days=days)
    )
    titles: List[str] = []
    for (raw,) in (await session.execute(q)).all():
        try:
            titles += DayMenu.model_validate_json(raw).dish_titles()
        except ValueError:
            continue
    return titles


def _dish_rel(m: PlanMeal) -> str:
    return dish_rel(m.photo_query or m.title)


def enqueue_dish_image(m: PlanMeal, images: Optional[DishImageWorker]) -> None:
    """Rasmi hali yo'q taom navbatga qo'yiladi (masalan server qayta ishga tushgan bo'lsa)."""
    if images is not None:
        images.enqueue(_dish_rel(m), m.photo_query or m.title, m.title, ", ".join(i.name for i in m.items))


def dish_image_url(m: PlanMeal, images: Optional[DishImageWorker]) -> Optional[str]:
    rel = _dish_rel(m)
    return media_url(rel) if images is not None and images.exists(rel) else None


def dish_image_credit(m: PlanMeal, images: Optional[DishImageWorker]) -> Optional[str]:
    c = images.credit(_dish_rel(m)) if images is not None else None
    if not c:
        return None
    if c.get("source") == "ai":
        return "AI yaratgan rasm"
    return " · ".join(x for x in (c.get("creator"), c.get("license"), c.get("source")) if x)[:120] or None


async def favorite_ids(session: AsyncSession, user_id: int) -> Dict[str, int]:
    """Sevimli taomlar: key → favorite id."""
    q = select(FavoriteDish.key, FavoriteDish.id).where(FavoriteDish.user_id == user_id)
    return {k: i for k, i in (await session.execute(q)).all()}


def log_dish(session: AsyncSession, user: User, pm: PlanMeal) -> Meal:
    """Butun taom (masalan nonushta) bitta yozuv bo'lib bugungi ro'yxatga qo'shiladi (commit qilinmaydi).
    Gramm keyin o'zgartirilsa — qiymatlar proporsional qayta hisoblanadi."""
    total = PlanItem(
        name=pm.title, grams=sum(i.grams for i in pm.items), kcal=sum(i.kcal for i in pm.items),
        p=sum(i.p for i in pm.items), f=sum(i.f for i in pm.items), c=sum(i.c for i in pm.items),
    )
    meal = Meal(user_id=user.id, name=pm.title[:200], grams=round(total.grams), source="plan",
                eaten_at=utcnow(), photo=None, **item_per_100g(total))  # ratsion taomlari rasmsiz
    meal.recalc()
    session.add(meal)
    return meal


def _plan_view(row: MealPlan, user: User, images: Optional[DishImageWorker] = None,
               favorites: Optional[Dict[str, int]] = None):
    menu = DayMenu.model_validate_json(row.menu_json)
    for m in menu.meals:
        enqueue_dish_image(m, images)
    favs = favorites or {}
    return plan_out(
        menu, row.day, user.daily_kcal_goal,
        json.loads(row.eaten_json or "[]"), max(0, MAX_PLAN_VARIANTS - row.variant), row.provider,
        image_url=lambda m: dish_image_url(m, images), image_credit=lambda m: dish_image_credit(m, images),
        image_pending=lambda m: images is not None and images.is_pending(_dish_rel(m)),
        favorite_id=lambda m: favs.get(m.key),
    )


def _swap_next_variant(row: MealPlan) -> bool:
    """Oldindan tuzilgan variant bo'lsa — darhol almashtiramiz (AI kutilmaydi)."""
    if not row.next_menu_json:
        return False
    row.menu_json, row.provider = row.next_menu_json, row.next_provider
    row.variant += 1
    row.eaten_json = "[]"
    row.next_menu_json = row.next_provider = None
    return True


async def _plan_prompt(session: AsyncSession, user: User, day: date, row: Optional[MealPlan],
                       products: str) -> str:
    avoid = await _recent_dishes(session, user.id, day)
    if row is not None:
        avoid += DayMenu.model_validate_json(row.menu_json).dish_titles()
    variant = 0 if row is None else row.variant + 1
    return build_user_prompt(user, day, avoid, variant, products)


def _log_attempts(session: AsyncSession, user_id: int, attempts) -> None:
    for a in attempts:
        session.add(AILog(user_id=user_id, kind="plan", provider=a.provider, model=a.model, ok=a.ok,
                          latency_ms=a.latency_ms, error=(a.error or None) and a.error[:1000]))


def _store_menu(session: AsyncSession, row: Optional[MealPlan], user: User, day: date, menu: DayMenu,
                provider: str) -> MealPlan:
    if row is None:
        row = MealPlan(user_id=user.id, day=day, variant=0)
        session.add(row)
    else:
        row.variant += 1
    row.menu_json = menu.model_dump_json()
    row.eaten_json = "[]"
    row.provider = provider
    row.next_menu_json = row.next_provider = None  # eski tayyor variant endi mos emas — fonda qayta tuziladi
    return row


async def _load_plan_row(session: AsyncSession, user: User, day: date) -> Optional[MealPlan]:
    q = select(MealPlan).where(MealPlan.user_id == user.id, MealPlan.day == day)
    return (await session.execute(q)).scalar_one_or_none()


async def get_today_plan(
    session: AsyncSession, chain: FoodRecognizerChain, user: User, regenerate: bool = False,
    images: Optional[DishImageWorker] = None, day: Optional[date] = None, products: str = "",
):
    """Bugungi (yoki `day`) ratsionni qaytaradi; yo'q bo'lsa (yoki "boshqa variant" so'ralsa) AI bilan tuzadi.
    "Boshqa variant" uchun fonda tayyorlab qo'yilgan variant bo'lsa — u darhol almashtiriladi.
    `products` — foydalanuvchida bor mahsulotlar: ratsion faqat ulardan tuziladi (yangi variant hisoblanadi)."""
    if user.onboarded_at is None:
        raise NotOnboarded()
    products = " ".join((products or "").split())[:500]
    regenerate = regenerate or bool(products)
    today = day or local_today(user_tz(user.timezone))

    async with _lock_for(user.id):
        row = await _load_plan_row(session, user, today)
        if row is not None and not regenerate:
            return _plan_view(row, user, images, await favorite_ids(session, user.id))
        if row is not None and row.variant >= MAX_PLAN_VARIANTS:
            raise NoVariantsLeft()
        if row is not None and not products and _swap_next_variant(row):
            await session.commit()
            return _plan_view(row, user, images, await favorite_ids(session, user.id))

        prompt = await _plan_prompt(session, user, today, row, products)
        try:
            out = await chain.generate(plan_system_prompt(user.goal), prompt, parse_menu, temperature=0.9,
                                       timeout_seconds=PLAN_TIMEOUT)
            attempts = out.attempts
        except AllProvidersFailed as e:
            out, attempts = None, e.attempts
        _log_attempts(session, user.id, attempts)
        if out is None:
            await session.commit()
            raise AIUnavailable()

        menu = fit_to_target(out.value, user.daily_kcal_goal)
        menu.products = products
        row = _store_menu(session, row, user, today, menu, out.provider)
        await session.commit()
        return _plan_view(row, user, images, await favorite_ids(session, user.id))


def _meal_preview(index: int, pm: PlanMeal, images: Optional[DishImageWorker]) -> dict:
    """Oqim paytida (butun ratsion tayyor bo'lmasdan) ko'rsatiladigan taom kartasi."""
    from .mealplan import PlanMealOut

    enqueue_dish_image(pm, images)
    return PlanMealOut(
        index=index, type=pm.type, label=MEAL_LABEL[pm.type], title=pm.title, time=pm.time, note=pm.note,
        items=pm.items, steps=pm.steps, image_url=dish_image_url(pm, images),
        image_credit=dish_image_credit(pm, images), image_pending=dish_image_url(pm, images) is None,
        eaten=False, key=pm.key, **pm.macros(),
    ).model_dump(mode="json")


async def stream_today_plan(
    session: AsyncSession, chain: FoodRecognizerChain, user: User, images: Optional[DishImageWorker] = None,
    products: str = "",
):
    """Ratsionni oqim bilan tuzadi: har bir taom tayyor bo'lishi bilan {"type": "meal"} hodisasi,
    oxirida {"type": "plan"} (to'liq, porsiyalari me'yorga moslangan). Tayyor variant bo'lsa — darhol "plan".
    Xatolar (NotOnboarded, NoVariantsLeft, AIUnavailable) birinchi hodisadan OLDIN ko'tariladi."""
    from .ai import ProviderError
    from .mealplan import MealStreamParser

    if user.onboarded_at is None:
        raise NotOnboarded()
    products = " ".join((products or "").split())[:500]
    today = local_today(user_tz(user.timezone))

    async with _lock_for(user.id):
        row = await _load_plan_row(session, user, today)
        if row is not None and row.variant >= MAX_PLAN_VARIANTS:
            raise NoVariantsLeft()
        if row is not None and not products and _swap_next_variant(row):
            await session.commit()
            yield {"type": "plan", "plan": _plan_view(row, user, images, await favorite_ids(session, user.id))
                   .model_dump(mode="json")}
            return

        prompt = await _plan_prompt(session, user, today, row, products)
        attempts: list = []
        parser, text, shown, menu, provider = MealStreamParser(), "", 0, None, None
        try:
            async for chunk in chain.stream(plan_system_prompt(user.goal), prompt, temperature=0.9,
                                            timeout_seconds=PLAN_TIMEOUT, attempts=attempts):
                text += chunk
                for obj in parser.feed(chunk):
                    try:
                        pm = PlanMeal.model_validate(obj)
                    except ValueError:
                        continue
                    yield {"type": "meal", "meal": _meal_preview(shown, pm, images)}
                    shown += 1
            menu = parse_menu(text)
            provider = next((a.provider for a in reversed(attempts) if a.ok), None)
        except (ProviderError, AllProvidersFailed, ValueError) as e:
            log.warning("Ratsion oqimi muvaffaqiyatsiz (%r) — oddiy so'rov bilan qayta", e)
            try:
                out = await chain.generate(plan_system_prompt(user.goal), prompt, parse_menu, temperature=0.9,
                                           timeout_seconds=PLAN_TIMEOUT)
                attempts += out.attempts
                menu, provider = out.value, out.provider
            except AllProvidersFailed as e2:
                attempts += e2.attempts
        _log_attempts(session, user.id, attempts)
        if menu is None:
            await session.commit()
            yield {"type": "error", "detail": str(AIUnavailable())}
            return
        menu = fit_to_target(menu, user.daily_kcal_goal)
        menu.products = products
        row = _store_menu(session, row, user, today, menu, provider)
        await session.commit()
        yield {"type": "plan", "plan": _plan_view(row, user, images, await favorite_ids(session, user.id))
               .model_dump(mode="json")}


async def ensure_next_variant(sessionmaker, chain: FoodRecognizerChain, user_id: int,
                              images: Optional[DishImageWorker] = None) -> bool:
    """Fon vazifasi: bugungi ratsion uchun keyingi variantni oldindan tuzib qo'yadi (rasmlari bilan) —
    "Boshqa variant" bosilganda kutish bo'lmaydi."""
    async with sessionmaker() as session:
        user = await session.get(User, user_id)
        if user is None or user.onboarded_at is None:
            return False
        today = local_today(user_tz(user.timezone))
        row = await _load_plan_row(session, user, today)
        if row is None or row.next_menu_json or row.variant >= MAX_PLAN_VARIANTS:
            return False
        variant_before = row.variant
        prompt = await _plan_prompt(session, user, today, row, "")
        try:
            out = await chain.generate(plan_system_prompt(user.goal), prompt, parse_menu, temperature=0.9,
                                       timeout_seconds=PLAN_TIMEOUT)
        except AllProvidersFailed as e:
            _log_attempts(session, user.id, e.attempts)
            await session.commit()
            return False
        _log_attempts(session, user.id, out.attempts)
        menu = fit_to_target(out.value, user.daily_kcal_goal)
        await session.refresh(row)
        if row.variant != variant_before or row.next_menu_json:  # bu orada foydalanuvchi o'zi almashtirgan
            await session.commit()
            return False
        row.next_menu_json, row.next_provider = menu.model_dump_json(), out.provider
        await session.commit()
        for m in menu.meals:  # rasmlar ham oldindan topilsin
            enqueue_dish_image(m, images)
        return True


async def eat_plan_meal(session: AsyncSession, user: User, index: int,
                        images: Optional[DishImageWorker] = None):
    """Ratsiondagi ovqatni "Yedim" — tarkibidagi mahsulotlar bugungi ro'yxatga qo'shiladi."""
    tz = user_tz(user.timezone)
    q = select(MealPlan).where(MealPlan.user_id == user.id, MealPlan.day == local_today(tz))
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        raise LookupError("Bugungi ratsion topilmadi")
    menu = DayMenu.model_validate_json(row.menu_json)
    if not 0 <= index < len(menu.meals):
        raise LookupError("Bunday ovqat yo'q")
    eaten = set(json.loads(row.eaten_json or "[]"))
    if index in eaten:
        return _plan_view(row, user, images, await favorite_ids(session, user.id)), []

    added: List[Meal] = [log_dish(session, user, menu.meals[index])]
    eaten.add(index)
    row.eaten_json = json.dumps(sorted(eaten))
    await session.commit()
    return _plan_view(row, user, images, await favorite_ids(session, user.id)), added


async def reset_today_plan_if_untouched(session: AsyncSession, user: User) -> None:
    """Profil o'zgarganda bugungi ratsion yangi me'yorga mos kelmaydi — hech narsa yeyilmagan bo'lsa o'chiramiz."""
    tz = user_tz(user.timezone)
    today = local_today(tz)
    q = select(MealPlan).where(MealPlan.user_id == user.id, MealPlan.day >= today)
    rows = (await session.execute(q)).scalars().all()
    for row in rows:  # bugungi (yeyilmagan bo'lsa) va oldindan tuzilgan ertangi ratsion
        if row.day > today or json.loads(row.eaten_json or "[]") == []:
            await session.delete(row)
    await session.commit()


PREPARE_TOMORROW_FROM_HOUR = 18  # shu soatdan keyin ertangi ratsion ham oldindan tuziladi


async def ensure_today_plan(sessionmaker, chain: FoodRecognizerChain, user_id: int,
                            images: Optional[DishImageWorker] = None) -> bool:
    """Fon vazifasi: bugungi ratsion yo'q bo'lsa tuzib qo'yadi, kechqurun esa ertangisini ham —
    yarim tunda yangi kun boshlanganda ratsion va rasmlari allaqachon tayyor turadi.
    Xatoni yutadi (keyingi safar qayta uriniladi)."""
    async with sessionmaker() as session:
        user = await session.get(User, user_id)
        if user is None or user.onboarded_at is None:
            return False
        try:
            await get_today_plan(session, chain, user, images=images)
            tz = user_tz(user.timezone)
            if datetime.now(tz).hour >= PREPARE_TOMORROW_FROM_HOUR:
                await get_today_plan(session, chain, user, images=images, day=local_today(tz) + timedelta(days=1))
            return True
        except (AIUnavailable, NotOnboarded):
            return False
        except Exception:
            log.exception("Ratsionni oldindan tuzib bo'lmadi (user %s)", user_id)
            return False


# ---------- AI trener (chat) ----------

DAILY_CHAT_LIMIT = 60


class ChatLimitReached(Exception):
    def __init__(self):
        super().__init__(f"Bugun uchun savollar limiti tugadi ({DAILY_CHAT_LIMIT} ta). Ertaga davom etamiz!")


async def chat_history(session: AsyncSession, user_id: int, limit: int = 50) -> List[ChatMessage]:
    q = (select(ChatMessage).where(ChatMessage.user_id == user_id)
         .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(limit))
    return list(reversed((await session.execute(q)).scalars().all()))


async def clear_chat(session: AsyncSession, user_id: int) -> None:
    from sqlalchemy import delete
    await session.execute(delete(ChatMessage).where(ChatMessage.user_id == user_id))
    await session.commit()


async def _trainer_context(session: AsyncSession, user: User) -> str:
    from .trainer import build_context

    tz = user_tz(user.timezone)
    today = local_today(tz)
    meals = await today_meals(session, user)
    plan_summary = None
    q = select(MealPlan).where(MealPlan.user_id == user.id, MealPlan.day == today)
    row = (await session.execute(q)).scalar_one_or_none()
    if row is not None:
        menu = DayMenu.model_validate_json(row.menu_json)
        eaten = set(json.loads(row.eaten_json or "[]"))
        plan_summary = "; ".join(
            f"{MEAL_LABEL[m.type]} {m.time} — {m.title} ({m.kcal:.0f} kkal){' ✓yedi' if i in eaten else ''}"
            for i, m in enumerate(menu.meals)
        )
    start, end = day_bounds_utc(today - timedelta(days=7), tz, days=7)
    week = await meals_between(session, user.id, start, end)
    days_logged = {m.eaten_at.astimezone(tz).date() for m in week}
    week_avg = sum(m.kcal for m in week) / len(days_logged) if days_logged else None
    return build_context(user, meals, plan_summary, week_avg, datetime.now(tz))


async def ask_trainer(session: AsyncSession, chain: FoodRecognizerChain, user: User, question: str):
    """Savolni saqlaydi, AI trener javobini oladi va saqlaydi. (savol, javob) qaytaradi."""
    from .trainer import build_prompt, parse_reply, system_prompt

    question = question.strip()[:2000]
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    used = (await session.execute(select(func.count()).select_from(ChatMessage).where(
        ChatMessage.user_id == user.id, ChatMessage.role == "user", ChatMessage.created_at >= since))).scalar_one()
    if used >= DAILY_CHAT_LIMIT:
        raise ChatLimitReached()

    history = await chat_history(session, user.id, limit=12)
    prompt = build_prompt(await _trainer_context(session, user), history, question)
    user_msg = ChatMessage(user_id=user.id, role="user", content=question)
    session.add(user_msg)
    try:
        out = await chain.generate(system_prompt(user.goal), prompt, parse_reply, temperature=0.7,
                                   timeout_seconds=45, json_output=False)
        attempts = out.attempts
    except AllProvidersFailed as e:
        out, attempts = None, e.attempts
    for a in attempts:
        session.add(AILog(user_id=user.id, kind="chat", provider=a.provider, model=a.model, ok=a.ok,
                          latency_ms=a.latency_ms, error=(a.error or None) and a.error[:1000]))
    if out is None:
        await session.commit()  # savol saqlanib qoladi — tarixda ko'rinadi
        raise AIUnavailable()
    reply = ChatMessage(user_id=user.id, role="assistant", content=out.value)
    session.add(reply)
    await session.commit()
    return user_msg, reply
