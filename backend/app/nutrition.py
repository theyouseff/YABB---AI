"""Kunlik kaloriya va makro me'yorini hisoblash.

- Asosiy almashinuv (BMR): Mifflin-St Jeor formulasi
- Kunlik sarf (TDEE): BMR × faollik koeffitsienti
- Ozish/semirish: 1 kg yog' ≈ 7700 kkal → haftalik tezlikka qarab kunlik kamomad/ortiqcha
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Optional

Sex = Literal["male", "female"]
Goal = Literal["lose", "maintain", "gain"]
Pace = Literal["slow", "normal", "fast"]
Activity = Literal["low", "medium", "high"]

KCAL_PER_KG = 7700

# kam: o'tirib ishlash, deyarli sport yo'q; o'rtacha: kuniga 7-10 ming qadam yoki haftada 3-4 mashg'ulot;
# ko'p: jismoniy ish yoki deyarli har kuni mashg'ulot
ACTIVITY_FACTOR = {"low": 1.2, "medium": 1.55, "high": 1.725}

# kg/hafta
PACE_KG_PER_WEEK = {
    "lose": {"slow": 0.25, "normal": 0.5, "fast": 0.75},
    "gain": {"slow": 0.25, "normal": 0.35, "fast": 0.5},
}

# Xavfsiz minimum (shifokor nazoratisiz bundan pastga tushmaslik tavsiya etiladi)
MIN_KCAL = {"female": 1200, "male": 1500}

# Oqsil g / kg tana vazni
PROTEIN_PER_KG = {"lose": 1.8, "maintain": 1.5, "gain": 1.8}
FAT_SHARE = 0.27  # kaloriyaning ~27% yog'dan


@dataclass
class Plan:
    bmr: int
    tdee: int
    daily_kcal: int
    protein_g: int
    fat_g: int
    carbs_g: int
    kg_per_week: float
    weeks_to_target: Optional[int]
    limited_by_minimum: bool  # tezlik juda katta bo'lgani uchun minimumga cheklandi


def protein_reference_kg(weight_kg: float, height_cm: float, goal: str,
                         target_weight_kg: Optional[float] = None) -> float:
    """Oqsil qaysi vazndan hisoblanadi. Semizlikda (BMI >= 30) hozirgi vazn emas — maqsad vazn (ozishda),
    lekin bo'y uchun BMI 25 dagi vazndan kam emas: yog' to'qimasiga oqsil kerak emas, ortiqcha oqsil
    esa kaloriyani uglevod va yog'dan "yeb qo'yadi"."""
    h = height_cm / 100
    if weight_kg / (h * h) < 30:
        return weight_kg
    floor = 25 * h * h
    ref = target_weight_kg if goal == "lose" and target_weight_kg else floor
    return min(weight_kg, max(floor, ref))


def bmr_mifflin(sex: Sex, weight_kg: float, height_cm: float, age: int) -> float:
    base = 10 * weight_kg + 6.25 * height_cm - 5 * age
    return base + 5 if sex == "male" else base - 161


def calculate_plan(
    *,
    sex: Sex,
    age: int,
    height_cm: float,
    weight_kg: float,
    activity: Activity,
    goal: Goal,
    target_weight_kg: Optional[float] = None,
    pace: Pace = "normal",
) -> Plan:
    bmr = bmr_mifflin(sex, weight_kg, height_cm, age)
    tdee = bmr * ACTIVITY_FACTOR[activity]

    kg_per_week = 0.0 if goal == "maintain" else PACE_KG_PER_WEEK[goal][pace]
    delta = kg_per_week * KCAL_PER_KG / 7
    kcal = tdee - delta if goal == "lose" else tdee + delta if goal == "gain" else tdee

    limited = False
    floor = MIN_KCAL[sex]
    if kcal < floor:
        kcal, limited = floor, True
        # Cheklangandan keyin haqiqiy tezlik
        kg_per_week = max(0.0, (tdee - kcal) * 7 / KCAL_PER_KG)

    kcal = int(round(kcal / 10) * 10)

    weeks = None
    if goal != "maintain" and target_weight_kg and kg_per_week > 0:
        weeks = math.ceil(abs(weight_kg - target_weight_kg) / kg_per_week)

    protein = round(PROTEIN_PER_KG[goal] * protein_reference_kg(weight_kg, height_cm, goal, target_weight_kg))
    fat = round(kcal * FAT_SHARE / 9)
    carbs = max(0, round((kcal - protein * 4 - fat * 9) / 4))

    return Plan(
        bmr=int(round(bmr)),
        tdee=int(round(tdee)),
        daily_kcal=kcal,
        protein_g=protein,
        fat_g=fat,
        carbs_g=carbs,
        kg_per_week=round(kg_per_week, 2),
        weeks_to_target=weeks,
        limited_by_minimum=limited,
    )
