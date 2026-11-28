"""Bot xabarlari va tugmalari (HTML formatida)."""
from __future__ import annotations

from datetime import tzinfo
from html import escape
from typing import List, Optional, Sequence

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from ..models import Meal
from ..schemas import Totals

MAX_BUTTON_MEALS = 12

WELCOME = (
    "Salom, <b>{name}</b>! 👋\n\n"
    "Men ovqatingiz kaloriyasini hisoblayman.\n\n"
    "📷 <b>Ovqat rasmini yuboring</b> — men uni taniyman, kaloriya va "
    "oqsil/yog'/uglevodni hisoblab, <b>bugungi ro'yxatga o'zim qo'shaman</b>.\n\n"
    "Buyruqlar:\n"
    "/bugun — bugun nima yeganingiz va jami kaloriya\n"
    "/ratsion — bugun nima yeyish kerak (har kuni yangi)\n"
    "/hisobot — kun yakuni: oqsil, yog', uglevod va maslahat\n"
    "💬 Istalgan savolni shunchaki yozing — AI trener javob beradi\n"
    "/maqsad 2200 — kunlik kaloriya maqsadini o'zgartirish\n"
    "/yordam — yordam\n\n"
    "Har kuni yarim tunda yangi kun boshlanadi 🌙"
)

ONBOARD_HINT = (
    "\n\n👤 <b>Avval profilingizni to'ldiring:</b> «📱 Ilovani ochish» tugmasini bosing — "
    "bo'y, vazn va maqsadingizga qarab kunlik kaloriya me'yoringiz hisoblanadi."
)

HELP = (
    "📷 Ovqat rasmini yuboring — qolganini o'zim qilaman.\n\n"
    "• Gramm noto'g'ri bo'lsa — ovqat tugmasini (✏️) bosing va to'g'ri grammni yozing\n"
    "• Keraksiz yozuvni 🗑 bilan o'chiring\n"
    "• /bugun — bugungi ro'yxat\n"
    "• /ratsion — bugungi ovqatlanish rejasi\n"
    "• /hisobot — kun yakuni (har kuni 21:30 da o'zim ham yuboraman)\n"
    "• /maqsad 2200 — kunlik maqsad"
)

HINT = ("Ovqat rasmini yuboring 📷 — kaloriyasini hisoblab, bugungi ro'yxatga qo'shaman.\n"
        "💬 Yoki savolingizni yozing — AI trener javob beradi.")

TRAINER_INTRO = (
    "🏋️ <b>AI trener</b> shu yerda!\n\n"
    "Istalgan savolni oddiy xabar qilib yozing. Men sizning profilingiz, bugun yeganlaringiz va "
    "ratsioningizni bilaman. Masalan:\n"
    "• <i>Bugun kechqurun nima yesam bo'ladi?</i>\n"
    "• <i>Qorin yog'ini qanday ketkazaman?</i>\n"
    "• <i>Uyda bajariladigan mashg'ulot rejasi tuzib ber</i>"
)
ANALYZING = "⏳ Rasm tahlil qilinmoqda..."
NOT_FOOD = "🤔 Rasmda ovqat topa olmadim. Ovqatni yaqinroqdan, yorug' joyda rasmga olib ko'ring."


def fmt_num(x: float) -> str:
    return str(int(round(x)))


def progress_bar(kcal: float, goal: int, width: int = 10) -> str:
    if goal <= 0:
        return ""
    ratio = kcal / goal
    filled = min(width, int(round(ratio * width)))
    return "▓" * filled + "░" * (width - filled)


def today_block(totals: Totals, goal: int) -> str:
    pct = int(round(totals.kcal / goal * 100)) if goal else 0
    left = goal - totals.kcal
    status = f"qoldi {fmt_num(left)} kkal" if left >= 0 else f"⚠️ {fmt_num(-left)} kkal oshdi"
    return (
        f"📊 <b>Bugun: {fmt_num(totals.kcal)} / {goal} kkal</b> ({pct}%)\n"
        f"{progress_bar(totals.kcal, goal)}  {status}\n"
        f"O {fmt_num(totals.protein)} g · Y {fmt_num(totals.fat)} g · U {fmt_num(totals.carbs)} g"
    )


def meal_line(m: Meal) -> str:
    return (
        f"• <b>{escape(m.name, quote=False)}</b> — {fmt_num(m.grams)} g — <b>{fmt_num(m.kcal)} kkal</b>\n"
        f"   O {fmt_num(m.protein)} · Y {fmt_num(m.fat)} · U {fmt_num(m.carbs)}"
    )


def recognition_text(saved: Sequence[Meal], totals: Totals, goal: int, remaining: int) -> str:
    lines = ["✅ <b>Bugungi ro'yxatga qo'shildi:</b>", ""]
    lines += [meal_line(m) for m in saved]
    lines += ["", today_block(totals, goal)]
    if remaining <= 5:
        lines += ["", f"ℹ️ Bugun yana {remaining} ta rasm tahlil qilish mumkin."]
    lines += ["", "<i>Gramm noto'g'ri bo'lsa — pastdagi tugmani bosib tuzating.</i>"]
    return "\n".join(lines)


def today_text(
    meals: Sequence[Meal], totals: Totals, goal: int, tz: tzinfo, header: Optional[str] = None
) -> str:
    lines = [header, ""] if header else []
    if not meals:
        lines += ["🍽 Bugun hali hech narsa qo'shilmagan.", "", HINT, "", today_block(totals, goal)]
        return "\n".join(lines)
    lines += ["🍽 <b>Bugun yeganlaringiz:</b>", ""]
    for m in meals:
        lines.append(f"<code>{m.eaten_at.astimezone(tz):%H:%M}</code> " + meal_line(m).lstrip("• "))
    lines += ["", today_block(totals, goal)]
    return "\n".join(lines)


def meals_keyboard(meals: Sequence[Meal], webapp_url: str = "") -> Optional[InlineKeyboardMarkup]:
    rows: List[List[InlineKeyboardButton]] = []
    for m in list(meals)[-MAX_BUTTON_MEALS:]:
        label = m.name if len(m.name) <= 22 else m.name[:21] + "…"
        rows.append([
            InlineKeyboardButton(text=f"✏️ {label} · {fmt_num(m.grams)} g", callback_data=f"edit:{m.id}"),
            InlineKeyboardButton(text="🗑", callback_data=f"del:{m.id}"),
        ])
    if webapp_url:
        rows.append([InlineKeyboardButton(text="📱 Ilovani ochish", web_app=WebAppInfo(url=webapp_url))])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def start_keyboard(webapp_url: str) -> Optional[InlineKeyboardMarkup]:
    if not webapp_url:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📱 Ilovani ochish", web_app=WebAppInfo(url=webapp_url))]
    ])


# ---------- Ratsion ----------
MEAL_EMOJI = {"breakfast": "🌅", "lunch": "🍲", "dinner": "🌙", "snack": "🍎"}
PLAN_BUILDING = "⏳ Ratsioningiz tuzilmoqda… (10–30 soniya)"


def plan_text(plan) -> str:
    lines = [f"🍽 <b>Bugungi ratsion</b> — {fmt_num(plan.total_kcal)} kkal",
             f"O {fmt_num(plan.total_protein)} g · Y {fmt_num(plan.total_fat)} g · U {fmt_num(plan.total_carbs)} g", ""]
    for m in plan.meals:
        mark = "✅ " if m.eaten else ""
        time = f" · {m.time}" if m.time else ""
        lines.append(f"{mark}{MEAL_EMOJI.get(m.type, '🍽')} <b>{m.label}{time}</b> — {fmt_num(m.kcal)} kkal")
        lines.append(f"<i>{escape(m.title, quote=False)}</i>")
        for it in m.items:
            lines.append(f"  • {escape(it.name, quote=False)} — {fmt_num(it.grams)} g ({fmt_num(it.kcal)} kkal)")
        if m.note:
            lines.append(f"  💡 {escape(m.note, quote=False)}")
        lines.append("")
    if plan.tips:
        lines.append("<b>Bugungi maslahatlar:</b>")
        lines += [f"• {escape(t, quote=False)}" for t in plan.tips]
    return "\n".join(lines).strip()


def plan_keyboard(plan, webapp_url: str = "") -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = []
    pending = [m for m in plan.meals if not m.eaten]
    for i in range(0, len(pending), 2):
        rows.append([
            InlineKeyboardButton(text=f"✅ Yedim: {m.label}", callback_data=f"plan_eat:{m.index}")
            for m in pending[i:i + 2]
        ])
    if plan.variants_left > 0:
        rows.append([InlineKeyboardButton(text=f"🔄 Boshqa variant ({plan.variants_left})", callback_data="plan_regen")])
    if webapp_url:
        rows.append([InlineKeyboardButton(text="📱 Ilovani ochish", web_app=WebAppInfo(url=webapp_url))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------- Kun yakuni ----------
SUMMARY_OFF = "🔕 Kunlik hisobot o'chirildi. Qayta yoqish: /hisobot"
SUMMARY_ON = "🔔 Kunlik hisobot yoqildi — har kuni kechqurun yuboraman."


def summary_keyboard(webapp_url: str = "", enabled: bool = True) -> InlineKeyboardMarkup:
    row: List[InlineKeyboardButton] = []
    if webapp_url:
        row.append(InlineKeyboardButton(text="📊 Batafsil", web_app=WebAppInfo(url=webapp_url)))
    row.append(InlineKeyboardButton(text="🔕 O'chirish", callback_data="sum_off") if enabled
               else InlineKeyboardButton(text="🔔 Har kuni yuborish", callback_data="sum_on"))
    return InlineKeyboardMarkup(inline_keyboard=[row])
