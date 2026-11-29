"""Kunlik ratsion: foydalanuvchi profiliga qarab AI tuzadigan ovqatlanish rejasi."""
from __future__ import annotations

from datetime import date
from typing import Callable, List, Literal, Optional, Sequence

from pydantic import BaseModel, Field, field_validator

from .ai.base import _extract_json
from .media import dish_key
from .models import User

MealType = Literal["breakfast", "lunch", "dinner", "snack"]

MEAL_LABEL = {"breakfast": "Nonushta", "lunch": "Tushlik", "dinner": "Kechki ovqat", "snack": "Tamaddi"}
WEEKDAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
from .knowledge import PLAN_KNOWLEDGE, plan_knowledge_for

GOAL_TEXT = {"lose": "lose weight (fat loss)", "maintain": "maintain weight", "gain": "gain weight (muscle)"}
ACTIVITY_TEXT = {"low": "low (sedentary)", "medium": "moderate", "high": "high"}


def goal_text(user) -> str:
    if user.goal == "gain" and getattr(user, "gain_type", None) == "mass":
        return "gain overall body weight (underweight person: calorie-dense meals, 4-5 eating occasions)"
    if user.goal == "gain":
        return ("gain MUSCLE (lean bulk, does strength training: high protein spread over 4-5 meals, "
                "carbs around workouts, minimal junk food)")
    return GOAL_TEXT.get(user.goal or "", "maintain weight")


class PlanItem(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    grams: float = Field(gt=0, le=2000)
    kcal: float = Field(ge=0, le=3000)
    p: float = Field(default=0, ge=0, le=300)  # oqsil, g
    f: float = Field(default=0, ge=0, le=300)  # yog', g
    c: float = Field(default=0, ge=0, le=500)  # uglevod, g


class PlanMeal(BaseModel):
    type: MealType
    title: str = Field(min_length=1, max_length=120)
    time: str = Field(default="", max_length=5)
    note: str = Field(default="", max_length=300)  # qisqa maslahat
    items: List[PlanItem] = Field(min_length=1, max_length=10)  # masalliqlar
    steps: List[str] = Field(default_factory=list, max_length=10)  # retsept: tayyorlash bosqichlari
    photo_query: str = Field(default="", max_length=120)  # rasm qidirish uchun inglizcha qisqa tavsif

    @field_validator("steps", mode="before")
    @classmethod
    def _clean_steps(cls, v):
        # Ba'zi modellar [{"step": "..."}] yoki bitta matn qaytaradi — hammasini ro'yxatga keltiramiz
        if isinstance(v, str):
            v = [x for x in v.split("\n")]
        out = []
        for s in v or []:
            if isinstance(s, dict):
                s = next((x for x in s.values() if isinstance(x, str)), "")
            if isinstance(s, str) and s.strip():
                out.append(s.strip()[:300])
        return out[:8]

    @property
    def kcal(self) -> float:
        return sum(i.kcal for i in self.items)

    @property
    def key(self) -> str:
        """Taomning barqaror identifikatori (rasm fayli nomi bilan bir xil)."""
        return dish_key(self.photo_query or self.title)

    def macros(self) -> dict:
        return {
            "kcal": round(self.kcal), "protein": round(sum(x.p for x in self.items), 1),
            "fat": round(sum(x.f for x in self.items), 1), "carbs": round(sum(x.c for x in self.items), 1),
        }


class DayMenu(BaseModel):
    meals: List[PlanMeal] = Field(min_length=3, max_length=6)
    tips: List[str] = Field(default_factory=list, max_length=5)
    # Foydalanuvchi "o'zimdagi mahsulotlardan" deb yozgan ro'yxat (AI emas, server to'ldiradi)
    products: str = ""

    @field_validator("tips")
    @classmethod
    def _short_tips(cls, v: List[str]) -> List[str]:
        return [t.strip()[:240] for t in v if t and t.strip()][:4]

    @property
    def kcal(self) -> float:
        return sum(m.kcal for m in self.meals)

    def dish_titles(self) -> List[str]:
        return [m.title for m in self.meals]


SYSTEM_PROMPT = """You are a certified sports nutritionist and dietitian in Uzbekistan.
You create ONE day of a practical meal plan (ratsion) for a specific person.

Rules:
- Use foods and dishes that are easy to buy and cook in Uzbekistan: local Uzbek dishes in healthy
  versions (e.g. mastava, moshxo'rda, sho'rva, dimlama, osh in a small portion, grilled tovuq/mol go'shti,
  baliq, tuxum, tvorog, qatiq, suzma, grechka, guruch, makaron, non, sabzavot salatlari, mevalar, yong'oq)
  plus simple international dishes (omlet, ovsyanka, grechka bilan tovuq, etc.).
- Hit the daily calorie target within ±5% and the protein target closely. Split: breakfast ~25%,
  lunch ~35%, dinner ~25-30%, 1-2 snacks for the rest.
- For weight LOSS: high protein, lots of vegetables, little sugar/fried food/white bread, filling meals.
  For weight GAIN: calorie-dense healthy foods, enough protein, 4-5 eating occasions.
- Every item must have realistic grams and its own kcal and macros (p = protein g, f = fat g, c = carbs g)
  for THAT amount, from standard nutrition databases.
- Make the day DIFFERENT from the dishes listed as "recently eaten" — do not repeat them.
- "items" are the INGREDIENTS of the dish (everything that goes in, incl. oil and bread), with grams.
- "steps": a short recipe — 3-6 clear cooking steps (for snacks that need no cooking: 1-2 steps).
- "note": one short useful hint (optional).
- "photo_query": 1-3 ENGLISH words naming the main dish, as you would search it on a photo site
  (e.g. "omelette", "chicken buckwheat", "uzbek plov", "lentil soup", "cottage cheese", "grilled salmon").
  For Uzbek/Central Asian dishes add the cuisine: "uzbek plov", "uzbek lagman", "uzbek samsa".
- Write all names, steps, notes and tips in Uzbek (Latin script), except photo_query.
- "tips": 2-3 short practical tips for THIS day that help reach the goal faster (water, steps, sleep, timing).
- Respond with ONLY JSON, no markdown.

JSON format:
{
  "meals": [
    {"type": "breakfast", "title": "Tvorogli nonushta", "time": "08:00",
     "photo_query": "cottage cheese",
     "items": [{"name": "Tvorog 5%", "grams": 200, "kcal": 242, "p": 34, "f": 10, "c": 6}],
     "steps": ["Tvorogni idishga soling.", "Bananni to'g'rab ustiga qo'ying.", "Yong'oq va asal qo'shing."],
     "note": "Kechqurundan tayyorlab qo'yish mumkin."}
  ],
  "tips": ["..."]
}
type is one of: breakfast, lunch, dinner, snack."""

BASE_PROMPT = SYSTEM_PROMPT
SYSTEM_PROMPT = BASE_PROMPT + "\n\n" + PLAN_KNOWLEDGE


def plan_system_prompt(goal: Optional[str]) -> str:
    """Ratsion uchun: umumiy qoidalar + maqsadga mos (ozish / massa / saqlash)."""
    return BASE_PROMPT + "\n\n" + plan_knowledge_for(goal)


def build_user_prompt(user: User, day: date, avoid: Sequence[str], variant: int = 0, products: str = "") -> str:
    age = date.today().year - user.birth_year if user.birth_year else "unknown"
    lines = [
        f"Date: {day.isoformat()} ({WEEKDAYS[day.weekday()]})",
        f"Person: {'male' if user.sex == 'male' else 'female'}, {age} years, "
        f"{user.height_cm:g} cm, {user.weight_kg:g} kg, activity {ACTIVITY_TEXT.get(user.activity or '', 'moderate')}",
        f"Goal: {goal_text(user)}"
        + (f", target weight {user.target_weight_kg:g} kg" if user.target_weight_kg else ""),
        f"Daily target: {user.daily_kcal_goal} kcal, protein {user.protein_goal or '?'} g, "
        f"fat {user.fat_goal or '?'} g, carbs {user.carbs_goal or '?'} g",
    ]
    if products:
        lines.append(
            "AVAILABLE PRODUCTS — the person has ONLY these at home (written in Uzbek/Russian): " + products + ". "
            "Build every meal ONLY from these products; you may add only water, salt, spices, herbs and a little "
            "cooking oil. Do not invent other ingredients. If a product list is too small for a meal, make the "
            "simplest possible meal from it. Still hit the daily calorie and protein targets as close as possible "
            "by adjusting portions. Mention in tips which 1-2 cheap products would improve the plan."
        )
    elif avoid:
        lines.append("Recently eaten (do NOT repeat): " + "; ".join(dict.fromkeys(avoid)))
    if variant:
        lines.append(f"This is alternative #{variant + 1} for the same day — make it clearly different.")
    lines.append("Create the meal plan JSON now.")
    return "\n".join(lines)


def parse_menu(text: str) -> DayMenu:
    """AI javobini tekshiradi. Yaroqsiz bo'lsa ValueError — zanjir keyingi provayderga o'tadi."""
    import json

    try:
        data = _extract_json(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"JSON emas: {text[:150]!r}") from e
    menu = DayMenu.model_validate(data)
    missing = {"breakfast", "lunch", "dinner"} - {m.type for m in menu.meals}
    if missing:
        raise ValueError(f"Ratsionda yetishmaydi: {', '.join(sorted(missing))}")
    if not 600 <= menu.kcal <= 8000:
        raise ValueError(f"Kaloriya yig'indisi g'alati: {menu.kcal}")
    return menu


def fit_to_target(menu: DayMenu, target_kcal: int, tolerance: float = 0.05) -> DayMenu:
    """AI kaloriyani biroz adashtirsa, porsiyalarni proporsional to'g'rilaymiz (gramm 5 ga yaxlitlanadi)."""
    total = menu.kcal
    if total <= 0 or abs(total - target_kcal) <= target_kcal * tolerance:
        return menu
    k = max(0.7, min(1.3, target_kcal / total))
    meals = []
    for m in menu.meals:
        items = []
        for it in m.items:
            grams = max(5.0, round(it.grams * k / 5) * 5)
            r = grams / it.grams  # yaxlitlangandan keyingi haqiqiy koeffitsient
            items.append(PlanItem(name=it.name, grams=grams, kcal=round(it.kcal * r),
                                  p=round(it.p * r, 1), f=round(it.f * r, 1), c=round(it.c * r, 1)))
        meals.append(m.model_copy(update={"items": items}))
    return menu.model_copy(update={"meals": meals})


def item_per_100g(item: PlanItem) -> dict:
    k = 100.0 / item.grams
    return {
        "kcal_100g": round(item.kcal * k, 1),
        "protein_100g": round(item.p * k, 1),
        "fat_100g": round(item.f * k, 1),
        "carbs_100g": round(item.c * k, 1),
    }


class PlanMealOut(BaseModel):
    index: int
    type: MealType
    label: str
    title: str
    time: str
    note: str
    items: List[PlanItem]
    steps: List[str]
    image_url: Optional[str] = None
    image_credit: Optional[str] = None  # "Muallif · CC BY 2.0 · flickr"
    image_pending: bool = False  # foto hozir fonda qidirilmoqda
    kcal: float
    protein: float
    fat: float
    carbs: float
    eaten: bool
    key: str = ""
    favorite_id: Optional[int] = None


class DishOut(BaseModel):
    """Sevimlilar va retseptlar ro'yxatidagi taom."""

    key: str
    title: str
    type: MealType
    label: str
    kcal: float
    protein: float
    fat: float
    carbs: float
    items: List[PlanItem]
    steps: List[str]
    note: str
    image_url: Optional[str] = None
    image_credit: Optional[str] = None
    favorite_id: Optional[int] = None
    last_date: Optional[date] = None


def dish_out(m: PlanMeal, image_url: Optional[str] = None, image_credit: Optional[str] = None,
             favorite_id: Optional[int] = None, last_date: Optional[date] = None) -> DishOut:
    return DishOut(
        key=m.key, title=m.title, type=m.type, label=MEAL_LABEL[m.type], items=m.items, steps=m.steps,
        note=m.note, image_url=image_url, image_credit=image_credit, favorite_id=favorite_id,
        last_date=last_date, **m.macros(),
    )


class PlanOut(BaseModel):
    date: date
    target_kcal: int
    total_kcal: float
    total_protein: float
    total_fat: float
    total_carbs: float
    meals: List[PlanMealOut]
    tips: List[str]
    variants_left: int
    provider: Optional[str] = None
    products: Optional[str] = None  # "o'zimdagi mahsulotlardan" tuzilgan bo'lsa — o'sha ro'yxat


def plan_out(menu: DayMenu, day: date, target_kcal: int, eaten: Sequence[int], variants_left: int,
             provider: Optional[str], image_url: Callable[[PlanMeal], Optional[str]] = lambda m: None,
             image_credit: Callable[[PlanMeal], Optional[str]] = lambda m: None,
             image_pending: Callable[[PlanMeal], bool] = lambda m: False,
             favorite_id: Callable[[PlanMeal], Optional[int]] = lambda m: None) -> PlanOut:
    meals = []
    for i, m in enumerate(menu.meals):
        meals.append(PlanMealOut(
            index=i, type=m.type, label=MEAL_LABEL[m.type], title=m.title, time=m.time, note=m.note,
            items=m.items, steps=m.steps, image_url=image_url(m), image_credit=image_credit(m),
            image_pending=image_pending(m), eaten=i in eaten, key=m.key, favorite_id=favorite_id(m),
            **m.macros(),
        ))
    return PlanOut(
        date=day, target_kcal=target_kcal,
        total_kcal=round(sum(m.kcal for m in meals)),
        total_protein=round(sum(m.protein for m in meals)),
        total_fat=round(sum(m.fat for m in meals)),
        total_carbs=round(sum(m.carbs for m in meals)),
        meals=meals, tips=menu.tips, variants_left=variants_left, provider=provider,
        products=menu.products or None,
    )


class MealStreamParser:
    """AI javobi bo'lak-bo'lak kelayotganda "meals" massividagi TO'LIQ yozilgan taomlarni ajratib beradi.
    Butun JSON tugashini kutmasdan birinchi taomni ekranga chiqarish uchun."""

    def __init__(self) -> None:
        self.buf = ""
        self.pos = 0          # qayergacha ko'rib chiqildi
        self.in_meals = False
        self.depth = 0        # massiv ichidagi {} chuqurligi
        self.start = -1       # joriy taom obyektining boshi
        self.in_str = False
        self.esc = False
        self.done = False

    def feed(self, chunk: str) -> List[dict]:
        import json

        self.buf += chunk
        out: List[dict] = []
        if not self.in_meals:
            k = self.buf.find('"meals"')
            if k < 0:
                return out
            b = self.buf.find("[", k)
            if b < 0:
                return out
            self.in_meals, self.pos = True, b + 1
        while self.pos < len(self.buf) and not self.done:
            ch = self.buf[self.pos]
            if self.in_str:
                if self.esc:
                    self.esc = False
                elif ch == "\\":
                    self.esc = True
                elif ch == '"':
                    self.in_str = False
            elif ch == '"':
                self.in_str = True
            elif ch == "{":
                if self.depth == 0:
                    self.start = self.pos
                self.depth += 1
            elif ch == "}":
                self.depth -= 1
                if self.depth == 0 and self.start >= 0:
                    try:
                        out.append(json.loads(self.buf[self.start:self.pos + 1]))
                    except ValueError:
                        pass
                    self.start = -1
            elif ch == "]" and self.depth == 0:
                self.done = True
            self.pos += 1
        return out
