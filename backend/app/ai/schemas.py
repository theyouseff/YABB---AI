from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


class Nutrition(BaseModel):
    """Berilgan gramm uchun hisoblangan qiymatlar."""

    grams: float
    kcal: float
    protein: float
    fat: float
    carbs: float


class FoodItem(BaseModel):
    """Rasmdagi bitta ovqat. Qiymatlar 100 g uchun."""

    name: str = Field(description="Ovqat nomi o'zbek tilida")
    name_en: Optional[str] = None
    confidence: float = Field(default=0.5, ge=0, le=1)
    kcal_100g: float = Field(ge=0)
    protein_100g: float = Field(default=0, ge=0)
    fat_100g: float = Field(default=0, ge=0)
    carbs_100g: float = Field(default=0, ge=0)
    estimated_grams: Optional[float] = Field(default=None, ge=0)
    # Ma'lumotnoma jadvalidagi kalit (app/food_db.py) — topilsa qiymatlar jadvaldan olinadi
    ref: Optional[str] = None
    # Shaxsiy porsiya moslashtirish (app/calibration.py): AI ning xom taxmini va moslandimi
    ai_grams: Optional[float] = None
    calibrated: bool = False

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp_confidence(cls, v):
        # Ba'zi modellar 0-100 oralig'ida qaytaradi
        try:
            v = float(v)
        except (TypeError, ValueError):
            return 0.5
        if v > 1:
            v = v / 100
        return max(0.0, min(1.0, v))

    def nutrition_for(self, grams: float) -> Nutrition:
        k = grams / 100.0
        return Nutrition(
            grams=round(grams, 1),
            kcal=round(self.kcal_100g * k, 1),
            protein=round(self.protein_100g * k, 1),
            fat=round(self.fat_100g * k, 1),
            carbs=round(self.carbs_100g * k, 1),
        )


class FoodResult(BaseModel):
    is_food: bool = True
    items: List[FoodItem] = Field(default_factory=list)
    provider: str = ""
    model: str = ""

    def total_for_estimated(self) -> Nutrition:
        """AI taxmin qilgan grammlar bo'yicha jami (gramm berilmagan bo'lsa 100 g)."""
        parts = [i.nutrition_for(i.estimated_grams or 100) for i in self.items]
        return Nutrition(
            grams=round(sum(p.grams for p in parts), 1),
            kcal=round(sum(p.kcal for p in parts), 1),
            protein=round(sum(p.protein for p in parts), 1),
            fat=round(sum(p.fat for p in parts), 1),
            carbs=round(sum(p.carbs for p in parts), 1),
        )
