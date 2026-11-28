"""Bo'y va vazn bo'yicha baho (BMI, JSST tasnifi) va tavsiya.

Frontend'dagi `src/body.ts` shu mantiqni takrorlaydi (anketada darhol ko'rsatish uchun). Bu yerda —
serverdagi xavfsizlik tekshiruvi va AI trener konteksti uchun.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

HEALTHY_MIN_BMI = 18.5
HEALTHY_MAX_BMI = 24.9


@dataclass
class BodyAssessment:
    bmi: float
    category: str  # severe_under | under | normal | over | obese1 | obese2 | obese3 | teen
    label: str
    healthy_min: float  # shu bo'y uchun sog'lom vazn oralig'i, kg
    healthy_max: float
    suggested_goal: str  # lose | maintain | gain
    suggested_target: Optional[float]
    see_doctor: bool


LABELS = {
    "severe_under": "Vazn juda kam",
    "under": "Vazn yetishmaydi",
    "normal": "Me'yoriy vazn",
    "over": "Ortiqcha vazn",
    "obese1": "I daraja semizlik",
    "obese2": "II daraja semizlik",
    "obese3": "III daraja semizlik",
    "teen": "18 yoshgacha",
}


def bmi_of(weight_kg: float, height_cm: float) -> float:
    h = height_cm / 100
    return weight_kg / (h * h)


def weight_at(bmi: float, height_cm: float) -> float:
    h = height_cm / 100
    return bmi * h * h


def assess(weight_kg: float, height_cm: float, age: Optional[int] = None) -> BodyAssessment:
    bmi = bmi_of(weight_kg, height_cm)
    lo, hi = weight_at(HEALTHY_MIN_BMI, height_cm), weight_at(HEALTHY_MAX_BMI, height_cm)
    if age is not None and age < 18:  # o'smirlarda kattalar shkalasi ishlamaydi
        cat, goal, target = "teen", "maintain", None
    elif bmi < 16:
        cat, goal, target = "severe_under", "gain", round(lo)
    elif bmi < HEALTHY_MIN_BMI:
        cat, goal, target = "under", "gain", round(lo)
    elif bmi < 25:
        cat, goal, target = "normal", "maintain", None
    elif bmi < 30:
        cat, goal, target = "over", "lose", round(hi)
    else:
        cat = "obese1" if bmi < 35 else "obese2" if bmi < 40 else "obese3"
        # Birinchi real bosqich: −10% (sog'liq uchun eng katta foyda shu yerda), lekin sog'lom chegaradan past emas
        goal, target = "lose", round(max(hi, weight_kg * 0.9))
    return BodyAssessment(
        bmi=round(bmi, 1), category=cat, label=LABELS[cat], healthy_min=round(lo), healthy_max=round(hi),
        suggested_goal=goal, suggested_target=target, see_doctor=cat in ("severe_under", "obese2", "obese3"),
    )


def unsafe_choice(goal: str, weight_kg: float, height_cm: float, target: Optional[float]) -> Optional[str]:
    """Sog'liq uchun xavfli tanlov bo'lsa — sababi (server buni qabul qilmaydi)."""
    lo = weight_at(HEALTHY_MIN_BMI, height_cm)
    if goal == "lose" and bmi_of(weight_kg, height_cm) < HEALTHY_MIN_BMI:
        return "Vazningiz hozir ham me'yordan kam — ozish sog'liq uchun xavfli"
    if goal == "lose" and target is not None and target < lo - 0.5:
        return f"Bu vazn bo'yingiz uchun juda kam. Sog'lom minimum: {round(lo)} kg"
    return None
