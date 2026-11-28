"""Ovqatlarning 100 g dagi ma'lumotnoma qiymatlari (tayyor holatda, odatiy retsept bo'yicha).

AI rasmda taomni taniydi va shu jadvaldagi kalitni (`ref`) tanlaydi — kaloriya va BJU modelning "taxmini"
emas, jadvaldan olinadi. Shunda bir xil taom har safar bir xil qiymat oladi va AI adashib 2 baravar
ko'p/kam yozib yubormaydi. Jadvalda yo'q taomlar uchun AI qiymatlari qoladi, lekin BJU va kaloriya
bir-biriga mos kelishi tekshiriladi (4·oqsil + 4·uglevod + 9·yog').

Manbalar: USDA FoodData Central, Skurixin (Rossiya kimyoviy tarkib jadvallari), O'zbek taomlari uchun
odatiy retseptlar bo'yicha hisob. Qiymatlar o'rtacha — porsiya va yog' miqdori uyda farq qilishi mumkin.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict, List, Optional

if TYPE_CHECKING:  # app.ai prompt shu fayldan jadvalni oladi — aylanma importdan qochish
    from .ai.schemas import FoodItem, FoodResult


@dataclass(frozen=True)
class Ref:
    key: str
    name: str  # o'zbekcha nom
    kcal: float
    protein: float
    fat: float
    carbs: float
    typical_g: Optional[int] = None  # odatiy porsiya / bitta dona (AI uchun mo'ljal)


# key, nom, kkal, oqsil, yog', uglevod, odatiy porsiya (g)
_ROWS = [
    # --- O'zbek taomlari ---
    ("osh", "Osh (palov)", 210, 6.5, 10.5, 22, 350),
    ("manti", "Manti", 220, 10, 11, 20, 60),          # bitta dona ~55-65 g
    ("chuchvara", "Chuchvara", 230, 11, 10, 25, 300),
    ("lagmon", "Lag'mon (suyuq)", 145, 6, 6, 17, 450),
    ("qovurma_lagmon", "Qovurma lag'mon", 190, 7, 9, 21, 350),
    ("somsa", "Somsa (go'shtli)", 300, 10, 17, 27, 100),  # bitta tandir somsa ~90-120 g
    ("somsa_kok", "Ko'k somsa", 230, 6, 11, 27, 90),
    ("shashlik_qoy", "Shashlik (qo'y go'shti)", 260, 18, 20, 1, 80),  # bitta six ~70-90 g
    ("shashlik_mol", "Shashlik (mol go'shti)", 220, 24, 13, 1, 80),
    ("shashlik_tovuq", "Shashlik (tovuq)", 190, 23, 10, 1, 90),
    ("lula_kabob", "Lula kabob", 280, 16, 23, 3, 90),
    ("tandir_gosht", "Tandir go'sht", 270, 24, 19, 0, 200),
    ("qozon_kabob", "Qozon kabob", 230, 10, 15, 14, 350),
    ("mastava", "Mastava", 75, 3.5, 3, 9, 400),
    ("shorva", "Sho'rva", 65, 4, 3.5, 5, 400),
    ("norin", "Norin", 220, 12, 9, 23, 250),
    ("dimlama", "Dimlama", 95, 5, 5, 7, 400),
    ("dolma", "Do'lma", 150, 8, 9, 9, 250),
    ("moshxorda", "Moshxo'rda", 90, 4.5, 2.5, 13, 400),
    ("moshkichiri", "Moshkichiri", 150, 6, 5, 21, 300),
    ("shirguruch", "Shirguruch", 120, 3, 3.5, 19, 300),
    ("chakchak", "Chak-chak", 450, 6, 19, 65, 50),
    ("holva", "Holva", 520, 12, 30, 52, 50),
    ("tandir_non", "Tandir non (obi non)", 270, 8.5, 2, 55, 250),  # butun non ~220-300 g
    ("patir", "Patir non", 330, 8, 10, 52, 300),
    ("qatiq", "Qatiq", 60, 3, 3.2, 4.5, 200),
    ("suzma", "Suzma", 150, 12, 9, 4, 100),
    ("choy", "Choy (shakarsiz)", 1, 0, 0, 0.2, 200),
    # --- Go'sht, baliq, tuxum ---
    ("tovuq_kokrak", "Tovuq ko'kragi (pishgan)", 165, 31, 3.6, 0, 150),
    ("tovuq_son", "Tovuq soni (terisi bilan)", 230, 24, 15, 0, 150),
    ("tovuq_gril", "Gril tovuq", 210, 20, 14, 0, 250),
    ("mol_goshti", "Mol go'shti (qaynatilgan)", 250, 26, 16, 0, 150),
    ("qoy_goshti", "Qo'y go'shti (pishgan)", 290, 25, 21, 0, 150),
    ("kotlet", "Kotlet", 240, 15, 16, 9, 100),
    ("baliq_qovurilgan", "Baliq (qovurilgan)", 200, 20, 11, 5, 150),
    ("baliq_pishgan", "Baliq (qaynatilgan/bug'da)", 120, 21, 4, 0, 150),
    ("sosiska", "Sosiska", 260, 11, 23, 2, 50),
    ("kolbasa", "Kolbasa (qaynatilgan)", 260, 12, 23, 2, 50),
    ("tuxum_qaynatilgan", "Tuxum (qaynatilgan)", 155, 13, 11, 1, 55),  # bitta tuxum ~50-60 g
    ("tuxum_qovurilgan", "Quymoq / qovurilgan tuxum", 190, 13, 15, 1, 110),
    # --- Garnir, yorma ---
    ("guruch", "Guruch (qaynatilgan)", 130, 2.7, 0.3, 28, 200),
    ("grechka", "Grechka (qaynatilgan)", 110, 4, 1, 21, 200),
    ("makaron", "Makaron (qaynatilgan)", 155, 5.5, 1, 31, 250),
    ("kartoshka_qaynatilgan", "Kartoshka (qaynatilgan)", 85, 2, 0.1, 19, 200),
    ("kartoshka_pyure", "Kartoshka pyuresi", 105, 2, 4, 15, 200),
    ("kartoshka_fri", "Kartoshka fri", 310, 3.5, 15, 41, 120),
    ("kartoshka_qovurilgan", "Qovurilgan kartoshka", 190, 3, 10, 22, 200),
    ("botqa_suv", "Suli bo'tqasi (suvda)", 70, 2.5, 1.4, 12, 250),
    ("botqa_sut", "Bo'tqa (sutda)", 105, 3.5, 3.5, 15, 250),
    ("pelmen", "Pelmen", 250, 11, 12, 25, 250),
    ("borsh", "Borsh", 50, 2, 2.5, 5, 400),
    # --- Salat, sabzavot, meva ---
    ("achchiq_chuchuk", "Achchiq-chuchuk salat", 25, 1, 0.2, 5, 150),
    ("sabzavot_salat_yogli", "Sabzavot salati (yog'li)", 80, 1, 6, 5, 150),
    ("olivye", "Olivye salat", 200, 5, 17, 7, 150),
    ("pomidor", "Pomidor", 18, 0.9, 0.2, 3.9, 120),
    ("bodring", "Bodring", 15, 0.7, 0.1, 3.6, 120),
    ("olma", "Olma", 52, 0.3, 0.2, 14, 180),
    ("banan", "Banan", 89, 1.1, 0.3, 23, 120),
    ("uzum", "Uzum", 69, 0.7, 0.2, 18, 150),
    ("tarvuz", "Tarvuz", 30, 0.6, 0.2, 7.5, 300),
    ("qovun", "Qovun", 35, 0.8, 0.2, 8, 300),
    ("anor", "Anor", 83, 1.7, 1.2, 19, 200),
    ("apelsin", "Apelsin", 47, 0.9, 0.1, 12, 150),
    # --- Sut mahsulotlari ---
    ("tvorog", "Tvorog (5%)", 121, 17, 5, 3, 150),
    ("smetana", "Smetana (20%)", 205, 2.8, 20, 3.2, 30),
    ("sut", "Sut (2.5%)", 52, 2.9, 2.5, 4.7, 250),
    ("kefir", "Kefir (2.5%)", 53, 2.9, 2.5, 4, 250),
    ("pishloq", "Pishloq (qattiq)", 360, 25, 28, 1, 30),
    ("yogurt_shirin", "Yogurt (shirin)", 95, 3.5, 2.5, 15, 150),
    # --- Yog'lar, yong'oqlar, shirinliklar ---
    ("sariyog", "Sariyog'", 750, 0.5, 82, 0.8, 10),
    ("osimlik_yogi", "O'simlik yog'i", 900, 0, 100, 0, 10),
    ("mayonez", "Mayonez", 630, 1, 67, 3, 20),
    ("yongoq", "Yong'oq", 654, 15, 65, 14, 30),
    ("bodom", "Bodom", 580, 21, 50, 22, 30),
    ("pista", "Pista", 560, 20, 45, 28, 30),
    ("pista_kungaboqar", "Kungaboqar pistasi", 580, 21, 51, 20, 30),
    ("shokolad", "Shokolad", 540, 5, 31, 59, 25),
    ("pechenye", "Pechenye", 450, 6, 17, 70, 40),
    ("tort", "Tort", 380, 5, 20, 45, 120),
    ("shakar", "Shakar", 400, 0, 0, 100, 10),
    ("asal", "Asal", 320, 0.3, 0, 80, 20),
    # --- Fast-fud, ichimliklar ---
    ("lavash", "Lavash / shaurma", 220, 11, 10, 22, 350),
    ("burger", "Burger", 260, 13, 12, 26, 220),
    ("pitsa", "Pitsa", 270, 11, 10, 33, 120),  # bitta bo'lak ~100-130 g
    ("hotdog", "Hot-dog", 250, 9, 14, 22, 150),
    ("cheburek", "Cheburek", 300, 9, 18, 25, 130),
    ("belyash", "Belyash", 290, 10, 16, 27, 110),
    ("kola", "Kola / gazli shirin ichimlik", 42, 0, 0, 10.6, 330),
    ("sharbat", "Sharbat (meva)", 45, 0.5, 0.1, 11, 250),
    ("kofe_sutli", "Kofe sutli (latte, shakarsiz)", 50, 2.8, 2.4, 4, 300),
]

REFS: Dict[str, Ref] = {r[0]: Ref(*r) for r in _ROWS}

# Gramm uchun aql chegarasi (rasmda bitta ovqat 3 kg bo'lishi deyarli imkonsiz)
MAX_ITEM_GRAMS = 3000
# kkal va BJU dan hisoblangan kkal shuncha farq qilsa — AI qiymati "ichki ziddiyatli", tuzatiladi
MACRO_MISMATCH = 0.2


def prompt_table() -> str:
    """AI promptiga qo'shiladigan ixcham jadval: `kalit: nom — kkal/oqsil/yog'/uglevod per 100 g (porsiya)`."""
    lines = []
    for r in REFS.values():
        portion = f", odatiy {r.typical_g} g" if r.typical_g else ""
        lines.append(f"{r.key}: {r.name} — {r.kcal:g}/{r.protein:g}/{r.fat:g}/{r.carbs:g}{portion}")
    return "\n".join(lines)


def macro_kcal(protein: float, fat: float, carbs: float) -> float:
    return 4 * protein + 4 * carbs + 9 * fat


def refine_item(item: "FoodItem") -> "FoodItem":
    """Jadvaldagi qiymatlarni qo'yadi (ref topilsa) yoki AI qiymatlarini ichki mantiq bo'yicha tuzatadi."""
    ref = REFS.get((item.ref or "").strip().lower()) if item.ref else None
    if ref is not None:
        item.kcal_100g, item.protein_100g, item.fat_100g, item.carbs_100g = ref.kcal, ref.protein, ref.fat, ref.carbs
    else:
        item.ref = None
        calc = macro_kcal(item.protein_100g, item.fat_100g, item.carbs_100g)
        if calc > 0 and item.kcal_100g > 0 and abs(calc - item.kcal_100g) / item.kcal_100g > MACRO_MISMATCH:
            # BJU odatda kaloriyadan aniqroq yoziladi (har biri alohida jadval qiymati) — kkal BJU dan olinadi
            item.kcal_100g = round(calc, 1)
        elif item.kcal_100g <= 0 and calc > 0:
            item.kcal_100g = round(calc, 1)
    if item.estimated_grams is not None:
        item.estimated_grams = max(1.0, min(MAX_ITEM_GRAMS, item.estimated_grams))
    return item


def refine(result: "FoodResult") -> "FoodResult":
    result.items = [refine_item(i) for i in result.items if i.name.strip()]
    if not result.items:
        result.is_food = False
    return result


def keys() -> List[str]:
    return list(REFS)
