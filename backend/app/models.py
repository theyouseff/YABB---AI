from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from sqlalchemy import BigInteger, Boolean, Date, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, UTCDateTime, utcnow


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # Telegram user id
    first_name: Mapped[str] = mapped_column(String(128), default="")
    username: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    language: Mapped[str] = mapped_column(String(8), default="uz")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Tashkent")
    daily_kcal_goal: Mapped[int] = mapped_column(Integer, default=2000)
    protein_goal: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fat_goal: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    carbs_goal: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    # --- Profil (ilovaga birinchi kirishda to'ldiriladi) ---
    last_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    sex: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)  # male | female
    birth_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height_cm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    weight_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    goal: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # lose | maintain | gain
    target_weight_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pace: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)  # slow | normal | fast
    gain_type: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)  # muscle | mass (vazn olishda)
    activity: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)  # low | medium | high
    onboarded_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)

    # --- Kun yakuni hisoboti (botga kechqurun) ---
    summary_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    last_summary_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # --- Suv eslatmasi (app/reminders.py) ---
    water_reminder: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    water_reminded_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)

    # --- Moslashuvchan TDEE (app/adaptive.py): haqiqiy sarf ovqat va vazn tarixidan ---
    adaptive_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    adaptive_tdee: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # kuzatilgan sarf, kkal
    adaptive_weight: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # formula bilan aralashtirish ulushi
    adaptive_updated_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class Meal(Base):
    __tablename__ = "meals"
    __table_args__ = (Index("ix_meals_user_eaten", "user_id", "eaten_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    grams: Mapped[float] = mapped_column(Float)

    # 100 g uchun qiymatlar — gramm o'zgarsa qayta hisoblash uchun saqlanadi
    kcal_100g: Mapped[float] = mapped_column(Float)
    protein_100g: Mapped[float] = mapped_column(Float, default=0)
    fat_100g: Mapped[float] = mapped_column(Float, default=0)
    carbs_100g: Mapped[float] = mapped_column(Float, default=0)

    # Shu porsiya uchun hisoblangan qiymatlar
    kcal: Mapped[float] = mapped_column(Float)
    protein: Mapped[float] = mapped_column(Float, default=0)
    fat: Mapped[float] = mapped_column(Float, default=0)
    carbs: Mapped[float] = mapped_column(Float, default=0)

    source: Mapped[str] = mapped_column(String(16), default="ai")  # ai | manual | plan
    ai_provider: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    photo: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)  # media/ ichidagi nisbiy yo'l
    eaten_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    def recalc(self) -> None:
        k = self.grams / 100.0
        self.kcal = round(self.kcal_100g * k, 1)
        self.protein = round((self.protein_100g or 0) * k, 1)
        self.fat = round((self.fat_100g or 0) * k, 1)
        self.carbs = round((self.carbs_100g or 0) * k, 1)


class AILog(Base):
    __tablename__ = "ai_logs"
    __table_args__ = (Index("ix_ai_logs_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(16), default="recognize", server_default="recognize")  # recognize | plan
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128))
    ok: Mapped[bool] = mapped_column(Boolean)
    latency_ms: Mapped[int] = mapped_column(Integer)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MealPlan(Base):
    """Bir kunlik ratsion (AI tuzgan). Har foydalanuvchiga kuniga bitta yozuv."""

    __tablename__ = "meal_plans"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_meal_plans_user_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)
    menu_json: Mapped[str] = mapped_column(Text)
    eaten_json: Mapped[str] = mapped_column(Text, default="[]")  # "Yedim" bosilgan ovqatlar indekslari
    variant: Mapped[int] = mapped_column(Integer, default=0)  # nechanchi "boshqa variant"
    provider: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    # Fonda oldindan tuzib qo'yilgan keyingi variant — "Boshqa variant" bosilganda darhol almashtiriladi
    next_menu_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    next_provider: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ChatMessage(Base):
    """AI trener bilan suhbat (bot va ilova uchun umumiy)."""

    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MediaFile(Base):
    """Rasmlar bazada (MEDIA_STORAGE=db): ovqat rasmlari va ratsion taomlari fotolari."""

    __tablename__ = "media_files"

    key: Mapped[str] = mapped_column(String(96), primary_key=True)  # meals/<uuid>.jpg | dishes/<hash>.jpg
    content: Mapped[bytes] = mapped_column(LargeBinary)
    content_type: Mapped[str] = mapped_column(String(32), default="image/jpeg")
    meta: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # muallif / litsenziya (JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class WaterLog(Base):
    """Ichilgan suv (ml). Manfiy qiymat — bekor qilish (undo)."""

    __tablename__ = "water_logs"
    __table_args__ = (Index("ix_water_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    ml: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class WeightLog(Base):
    """Vazn tarixi (grafik uchun). Oxirgi qiymat User.weight_kg ga ham yoziladi."""

    __tablename__ = "weight_logs"
    __table_args__ = (Index("ix_weight_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    kg: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class FavoriteDish(Base):
    """Sevimli taom — ratsiondagi PlanMeal nusxasi (JSON), key = media.dish_key(...)."""

    __tablename__ = "favorite_dishes"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_favorite_dishes_user_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    meal_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class BarcodeProduct(Base):
    """Shtrix kod bo'yicha mahsulot (Open Food Facts'dan yoki foydalanuvchi yorlig'idan AI o'qigan)."""

    __tablename__ = "barcode_products"

    code: Mapped[str] = mapped_column(String(14), primary_key=True)
    source: Mapped[str] = mapped_column(String(8), default="off")  # off | label | guess | miss (topilmadi)
    name: Mapped[str] = mapped_column(String(200), default="")
    brand: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    kcal_100g: Mapped[float] = mapped_column(Float, default=0)
    protein_100g: Mapped[float] = mapped_column(Float, default=0)
    fat_100g: Mapped[float] = mapped_column(Float, default=0)
    carbs_100g: Mapped[float] = mapped_column(Float, default=0)
    package_g: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # butun qadoq
    serving_g: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # bitta porsiya
    image_url: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AppMeta(Base):
    """Kichik sozlama/holat qiymatlari (masalan yuklangan shtrix kod bazasi versiyasi)."""

    __tablename__ = "app_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class PortionCalibration(Base):
    """Foydalanuvchining porsiya odati: haqiqiy gramm / AI taxmini (taom turi bo'yicha, app/calibration.py)."""

    __tablename__ = "portion_calibration"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    ref: Mapped[str] = mapped_column(String(40), primary_key=True)
    ratio: Mapped[float] = mapped_column(Float, default=1.0)
    n: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
