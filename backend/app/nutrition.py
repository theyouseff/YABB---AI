"""Kunlik kaloriya va makro me'yorini hisoblash.

- Asosiy almashinuv (BMR): Mifflin-St Jeor formulasi
- Kunlik sarf (TDEE): BMR × faollik koeffitsienti
- Ozish/semirish: 1 kg yog' ≈ 7700 kkal → haftalik tezlikka qarab kunlik kamomad/ortiqcha
- Ozish tezligi — vaznning FOIZI (katta vaznda tezroq, kichikda sekinroq), xavfsizlik chegaralari bilan
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Literal, Optional

Sex = Literal["male", "female"]
Goal = Literal["lose", "maintain", "gain"]
Pace = Literal["slow", "normal", "fast"]
Activity = Literal["low", "medium", "high"]
GainType = Literal["muscle", "mass"]  # mushak massasi (zalda) | umumiy vazn (juda ozg'inlar uchun)

KCAL_PER_KG = 7700

# kam: o'tirib ishlash, deyarli sport yo'q; o'rtacha: kuniga 7-10 ming qadam yoki haftada 3-4 mashg'ulot;
# ko'p: jismoniy ish yoki deyarli har kuni mashg'ulot
ACTIVITY_FACTOR = {"low": 1.2, "medium": 1.55, "high": 1.725}
# Semizlikda (BMI >= 30) koeffitsient butun vaznga ko'paytirilgani uchun sarf oshib ketadi — ehtiyotkorroq
ACTIVITY_FACTOR_OBESE = {"low": 1.2, "medium": 1.45, "high": 1.6}

# Ozish: haftasiga vaznning necha foizi (124 kg → 0.62 / 0.93 / 1.24 kg; 70 kg → 0.35 / 0.53 / 0.7 kg)
PACE_PCT_LOSE = {"slow": 0.005, "normal": 0.0075, "fast": 0.01}
# Semirish: kg/hafta. Mushak — sekinroq (yog' kam yig'iladi), umumiy vazn — tezroq
PACE_KG_GAIN = {
    "muscle": {"slow": 0.2, "normal": 0.3, "fast": 0.4},
    "mass": {"slow": 0.25, "normal": 0.4, "fast": 0.5},
}
PROTEIN_PER_KG_GAIN = {"muscle": 2.0, "mass": 1.6}  # mushak qurish uchun oqsil ko'proq
FAT_SHARE_GAIN = {"muscle": 0.25, "mass": 0.30}       # umumiy vaznda kaloriyaga boy ovqat yeyish osonroq
PACES = ("slow", "normal", "fast")


def max_deficit_share(bmi: float) -> float:
    """Kamomad kunlik sarfning ko'pi bilan shuncha qismi bo'lishi mumkin (mushak va sog'liq uchun)."""
    return 0.25 if bmi < 25 else 0.30 if bmi < 30 else 0.35

# Xavfsiz minimum (shifokor nazoratisiz bundan pastga tushmaslik tavsiya etiladi)
MIN_KCAL = {"female": 1200, "male": 1500}

# Oqsil g / kg tana vazni
PROTEIN_PER_KG = {"lose": 1.8, "maintain": 1.5, "gain": 1.8}
PROTEIN_PER_KG_FAST_LOSE = 2.0  # tez ozishda mushak yo'qolmasligi uchun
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
    limited_by_minimum: bool  # tezlik xavfsiz chegaradan (minimal kkal yoki maks. kamomad) oshgani uchun cheklandi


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
    gain_type: GainType = "muscle",
    tdee_adjust: Optional[Callable[[float], float]] = None,
) -> Plan:
    """tdee_adjust — formula bo'yicha sarfni haqiqiy natija bilan tuzatish (moslashuvchan TDEE, app/adaptive.py)."""
    bmr = bmr_mifflin(sex, weight_kg, height_cm, age)
    h = height_cm / 100
    bmi = weight_kg / (h * h)
    tdee = bmr * (ACTIVITY_FACTOR_OBESE if bmi >= 30 else ACTIVITY_FACTOR)[activity]
    if tdee_adjust is not None:
        tdee = tdee_adjust(tdee)

    limited = False
    if goal == "lose":
        kg_per_week = weight_kg * PACE_PCT_LOSE[pace]
        deficit = kg_per_week * KCAL_PER_KG / 7
        cap = tdee * max_deficit_share(bmi)
        if deficit > cap:
            deficit, limited = cap, True
        kcal = tdee - deficit
    elif goal == "gain":
        kg_per_week = PACE_KG_GAIN[gain_type if gain_type in PACE_KG_GAIN else "muscle"][pace]
        kcal = tdee + kg_per_week * KCAL_PER_KG / 7
    else:
        kg_per_week, kcal = 0.0, tdee

    floor = MIN_KCAL[sex]
    if kcal < floor:
        kcal, limited = floor, True
    if goal == "lose":  # cheklovlardan keyingi haqiqiy tezlik
        kg_per_week = max(0.0, (tdee - kcal) * 7 / KCAL_PER_KG)

    kcal = int(round(kcal / 10) * 10)

    weeks = None
    if goal != "maintain" and target_weight_kg and kg_per_week > 0:
        if goal == "lose" and target_weight_kg < weight_kg:
            # Vazn kamaygan sari tezlik ham kamayadi (foizda) — haftalik foiz bilan hisoblaymiz
            share = min(0.02, kg_per_week / weight_kg)
            weeks = math.ceil(math.log(target_weight_kg / weight_kg) / math.log(1 - share))
        else:
            weeks = math.ceil(abs(weight_kg - target_weight_kg) / kg_per_week)

    gt = gain_type if gain_type in PROTEIN_PER_KG_GAIN else "muscle"
    if goal == "gain":
        per_kg = PROTEIN_PER_KG_GAIN[gt]
    else:
        per_kg = PROTEIN_PER_KG_FAST_LOSE if goal == "lose" and pace == "fast" else PROTEIN_PER_KG[goal]
    protein = round(per_kg * protein_reference_kg(weight_kg, height_cm, goal, target_weight_kg))
    fat = round(kcal * (FAT_SHARE_GAIN[gt] if goal == "gain" else FAT_SHARE) / 9)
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


def pace_options(**profile) -> list:
    """Anketada tanlash uchun: har bir tezlikda kunlik kkal, haftalik kg va maqsadgacha haftalar."""
    out = []
    for pace in PACES:
        p = calculate_plan(**{**profile, "pace": pace})
        out.append({"pace": pace, "daily_kcal": p.daily_kcal, "kg_per_week": p.kg_per_week,
                    "weeks_to_target": p.weeks_to_target, "limited": p.limited_by_minimum})
    return out
