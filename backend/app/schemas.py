"""API so'rov/javob sxemalari."""
from __future__ import annotations

from datetime import date, datetime
from typing import List, Literal, Optional
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: Optional[str] = None
    username: Optional[str]
    language: str
    timezone: str
    daily_kcal_goal: int
    protein_goal: Optional[int]
    fat_goal: Optional[int]
    carbs_goal: Optional[int]
    # Profil
    onboarded: bool = False
    sex: Optional[str] = None
    age: Optional[int] = None
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    goal: Optional[str] = None
    target_weight_kg: Optional[float] = None
    pace: Optional[str] = None
    gain_type: Optional[str] = None
    activity: Optional[str] = None
    # Sozlamalar / kuzatuv
    summary_enabled: bool = True  # kun yakuni hisoboti botda (21:30)
    adaptive_enabled: bool = True  # moslashuvchan TDEE
    water_reminder: bool = False  # suv ichish eslatmasi botda
    water_goal_ml: int = 2000


class ProfileIn(BaseModel):
    """Ilovaga birinchi kirishdagi anketa (keyin Sozlamalardan o'zgartirish ham mumkin)."""

    first_name: str = Field(min_length=1, max_length=128)
    last_name: str = Field(default="", max_length=128)
    sex: Literal["male", "female"]
    age: int = Field(ge=12, le=100)
    height_cm: float = Field(ge=100, le=250)
    weight_kg: float = Field(ge=30, le=300)
    goal: Literal["lose", "maintain", "gain"]
    target_weight_kg: Optional[float] = Field(default=None, ge=30, le=300)
    pace: Literal["slow", "normal", "fast"] = "normal"
    # Vazn olishda: mushak massasi (zalda) yoki umumiy vazn (juda ozg'inlar uchun)
    gain_type: Literal["muscle", "mass"] = "muscle"
    activity: Literal["low", "medium", "high"]

    @field_validator("first_name", "last_name")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @model_validator(mode="after")
    def _check_target(self):
        if not self.first_name:
            raise ValueError("Ismni kiriting")
        if self.goal == "maintain":
            self.target_weight_kg = None
            return self
        if self.target_weight_kg is None:
            raise ValueError("Maqsad vaznini kiriting")
        if self.goal == "lose" and self.target_weight_kg >= self.weight_kg:
            raise ValueError("Ozish uchun maqsad vazni hozirgi vazndan kam bo'lishi kerak")
        if self.goal == "gain" and self.target_weight_kg <= self.weight_kg:
            raise ValueError("Semirish uchun maqsad vazni hozirgi vazndan ko'p bo'lishi kerak")
        from .body import unsafe_choice

        reason = unsafe_choice(self.goal, self.weight_kg, self.height_cm, self.target_weight_kg)
        if reason:
            raise ValueError(reason)
        return self


class PaceOption(BaseModel):
    pace: Literal["slow", "normal", "fast"]
    daily_kcal: int
    kg_per_week: float
    weeks_to_target: Optional[int]
    limited: bool  # xavfsizlik chegarasiga yetgan (bundan tezi mumkin emas)


class PlanOut(BaseModel):
    bmr: int
    tdee: int
    daily_kcal: int
    protein_g: int
    fat_g: int
    carbs_g: int
    kg_per_week: float
    weeks_to_target: Optional[int]
    limited_by_minimum: bool
    # Ozish/semirish uchun: uchala tezlik varianti (anketada tanlash uchun)
    options: List[PaceOption] = Field(default_factory=list)


class ProfileSaved(BaseModel):
    me: MeOut
    plan: PlanOut


class MeUpdate(BaseModel):
    daily_kcal_goal: Optional[int] = Field(default=None, ge=500, le=10000)
    protein_goal: Optional[int] = Field(default=None, ge=0, le=1000)
    fat_goal: Optional[int] = Field(default=None, ge=0, le=1000)
    carbs_goal: Optional[int] = Field(default=None, ge=0, le=2000)
    timezone: Optional[str] = None
    language: Optional[Literal["uz", "ru", "en"]] = None
    summary_enabled: Optional[bool] = None
    water_reminder: Optional[bool] = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        if v is not None and v not in available_timezones():
            raise ValueError("Noma'lum vaqt zonasi")
        return v


class NutritionOut(BaseModel):
    grams: float
    kcal: float
    protein: float
    fat: float
    carbs: float


class RecognizedItem(BaseModel):
    name: str
    name_en: Optional[str]
    confidence: float
    kcal_100g: float
    protein_100g: float
    fat_100g: float
    carbs_100g: float
    suggested_grams: float
    suggested: NutritionOut
    ref: Optional[str] = None          # ma'lumotnoma jadvalidagi taom turi
    ai_grams: Optional[float] = None   # AI ning xom taxmini (shaxsiy moslashtirishdan oldin)
    calibrated: bool = False           # taxmin foydalanuvchining odatiy porsiyasiga moslandi




class MealCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    grams: float = Field(gt=0, le=5000)
    kcal_100g: float = Field(ge=0, le=1000)
    protein_100g: float = Field(default=0, ge=0, le=100)
    fat_100g: float = Field(default=0, ge=0, le=100)
    carbs_100g: float = Field(default=0, ge=0, le=100)
    source: Literal["ai", "manual", "barcode"] = "ai"
    ai_provider: Optional[str] = Field(default=None, max_length=32)
    eaten_at: Optional[datetime] = None
    # Tanish paytida saqlangan rasm (RecognizeOut.photo) — faqat shu ko'rinishdagi yo'l qabul qilinadi
    photo: Optional[str] = Field(default=None, pattern=r"^meals/[0-9a-f]{32}\.jpg$")
    # Shaxsiy porsiya moslashtirish uchun (rasmdan tanilgan ovqat): taom turi va AI ning xom taxmini
    ref: Optional[str] = Field(default=None, max_length=40)
    ai_grams: Optional[float] = Field(default=None, gt=0, le=5000)


class MealBatchIn(BaseModel):
    """Rasmdan topilgan ovqatlar — foydalanuvchi grammni tasdiqlagach birdaniga saqlanadi."""

    items: List[MealCreate] = Field(min_length=1, max_length=10)


class MealUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    grams: Optional[float] = Field(default=None, gt=0, le=5000)
    eaten_at: Optional[datetime] = None


class MealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    grams: float
    kcal_100g: float
    protein_100g: float
    fat_100g: float
    carbs_100g: float
    kcal: float
    protein: float
    fat: float
    carbs: float
    source: str
    ai_provider: Optional[str]
    eaten_at: datetime
    photo_url: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def _photo_url(cls, data):
        # ORM obyektidan: Meal.photo → /media/... manzil
        photo = getattr(data, "photo", None)
        if photo and not isinstance(data, dict):
            return {**{k: getattr(data, k) for k in cls.model_fields if hasattr(data, k)}, "photo_url": f"/media/{photo}"}
        return data


class Totals(BaseModel):
    kcal: float = 0
    protein: float = 0
    fat: float = 0
    carbs: float = 0


class DayOut(BaseModel):
    date: date
    totals: Totals
    goal_kcal: int
    meals: List[MealOut]


class WeekDay(BaseModel):
    date: date
    totals: Totals
    meals_count: int


class WeekOut(BaseModel):
    goal_kcal: int
    days: List[WeekDay]
    average_kcal: float


class RecognizeOut(BaseModel):
    is_food: bool
    items: List[RecognizedItem]
    # auto_save=true bo'lsa bugungi ro'yxatga yozilgan ovqatlar (tahrirlash/o'chirish uchun id bilan)
    saved_meals: List[MealOut]
    today_totals: Totals
    goal_kcal: int
    provider: str
    model: str
    remaining_today: int
    photo: Optional[str] = None  # auto_save=false: grammni tasdiqlab saqlashda MealCreate.photo ga beriladi



# ---------- Suv ----------

class WaterIn(BaseModel):
    ml: int = Field(ge=-1000, le=1000)  # manfiy — bekor qilish

    @field_validator("ml")
    @classmethod
    def _not_zero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("Miqdor 0 bo'lmasligi kerak")
        return v


class AdaptiveOut(BaseModel):
    """Moslashuvchan TDEE holati: formula va haqiqiy sarf, ma'lumot yetarliligi."""

    enabled: bool
    ready: bool                      # haqiqiy sarf hisoblangan va me'yorda ishlatilyapti
    formula_tdee: Optional[int]      # Mifflin-St Jeor × faollik
    tdee: Optional[int]              # me'yorda ishlatilgan sarf (aralashtirilgan)
    observed_tdee: Optional[int]     # faqat ovqat + vazn tarixidan
    weight: float = 0                # haqiqiy natija ulushi 0..1
    daily_kcal: int
    avg_intake: Optional[int] = None
    kg_per_week: Optional[float] = None
    logged_days: int = 0
    weighins: int = 0
    span_days: int = 0
    need_logged_days: int
    need_weighins: int
    need_span_days: int


class AdaptiveIn(BaseModel):
    enabled: bool


class AdaptiveSaved(BaseModel):
    me: "MeOut"
    adaptive: AdaptiveOut


class WaterOut(BaseModel):
    date: date
    ml: int
    goal_ml: int


# ---------- Vazn ----------

class WeightIn(BaseModel):
    kg: float = Field(ge=30, le=300)


class WeightEntry(BaseModel):
    date: date
    kg: float


class WeightOut(BaseModel):
    current_kg: Optional[float] = None
    start_kg: Optional[float] = None
    target_kg: Optional[float] = None
    entries: List[WeightEntry]


class WeightSaved(BaseModel):
    me: MeOut
    weight: WeightOut


# ---------- Sevimlilar / retseptlar ----------

class FavoriteIn(BaseModel):
    """Bittasi: bugungi ratsiondagi ovqat indeksi yoki retseptlar tarixidagi taom kaliti."""

    plan_index: Optional[int] = Field(default=None, ge=0, le=20)
    recipe_key: Optional[str] = Field(default=None, min_length=1, max_length=40)

    @model_validator(mode="after")
    def _exactly_one(self):
        if (self.plan_index is None) == (self.recipe_key is None):
            raise ValueError("plan_index yoki recipe_key — faqat bittasini yuboring")
        return self


class DishEatOut(BaseModel):
    added: List[MealOut]
    day: DayOut
