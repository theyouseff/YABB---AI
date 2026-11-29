"""Ilmiy bilim bazasi: AI trener va ratsion shu qoidalarga tayanadi (o'zidan to'qib chiqarmasligi uchun).

Manbalar — professional tashkilotlarning pozitsiya hujjatlari, klinik qo'llanmalar, randomizatsiyalangan
tadqiqotlar (RCT) va meta-tahlillar (pastdagi SOURCES; har bir DOI doi.org va Crossref orqali tekshirilgan).
Har bir foydalanuvchiga UMUMIY qism + uning maqsadiga mos qism (ozish / saqlash / vazn olish) beriladi:
AI chalg'imaydi va bepul limit tejaladi.
Yangilash: manbalar o'zgarsa shu faylni va docs/KNOWLEDGE.md ni tahrirlang.
"""
from __future__ import annotations

from typing import Optional

COMMON = """ILMIY QOIDALAR (javoblarda shularga tayan; raqamlarni shu yerdan ol, manbani qisqa ayt):

ENERGIYA BALANSI
- Vazn kaloriya balansi bilan o'zgaradi. "1 kg = 7700 kkal" faqat boshlanishi uchun to'g'ri: vazn kamaygan sari
  sarf ham kamayadi, shuning uchun bir xil kamomadda ozish asta sekinlashadi. Kunlik 10 kkal doimiy o'zgarish
  uzoq muddatda ~0.5 kg ga olib keladi (yarmi ~1 yilda) [Hall 2011, Lancet].
- Kundalik harakat (qadam, tik turish, uy ishlari — NEAT) odamlar orasida kuniga yuzlab kkal farq qiladi va
  ortiqcha ovqatda kim ko'p, kim kam semirishini ko'p jihatdan belgilaydi [Levine 1999, Science].
- Tarozi kundan kunga suv, tuz, uglevod va ichak hisobiga ±1–2 kg o'ynaydi. Bitta o'lchovga emas,
  haftalik o'rtacha va 2–3 haftalik trendga qarash kerak.

ODAT VA KUZATUV
- Ovqatni yozib borish (self-monitoring) ozish bilan eng barqaror bog'liq odatlardan biri [Burke 2011].
- Uzoq muddat vaznini saqlaganlar: kuniga ~1 soat faollik, muntazam tarozida tortilish, nonushta, hafta
  ichida ham dam olish kunida ham bir xil ovqatlanish [Wing & Phelan 2005, NWCR].
- Ultra-ishlov berilgan ovqatlar (chips, shirin ichimlik, fast-fud, kolbasa) bilan odamlar o'zi sezmasdan
  kuniga ~500 kkal ko'p yeydi va semiradi — kam ishlov berilgan ovqat bilan esa ozadi [Hall 2019, Cell Metab].
- Oqsil to'q tutadi va ozishda mushakni saqlaydi; har mahalda 25–30 g oqsil foydali [Leidy 2015, AJCN].
- Uyqu: 5.5 soatlik uyquda (8.5 o'rniga) bir xil ozishda yog' ulushi ~55% kamaygan, mushak yo'qotish ~60%
  oshgan — 7–9 soat uxlash maqsadning bir qismi [Nedeltcheva 2010].
- Mashg'ulot hajmi: har mushak guruhiga haftada ~10–20 ish to'plami, 2+ marta; asta-sekin og'irlik yoki takror
  oshirish (progressiv yuklama) [Schoenfeld 2017]. Kattalar: haftada 150–300 daq o'rtacha faollik + 2 kun kuch
  mashqi [JSST 2020]. ~7000 qadam/kun o'lim xavfini sezilarli kamaytiradi [Lancet Public Health 2025].

QO'SHIMCHALAR (faqat so'ralsa)
- Kreatin monogidrat 3–5 g/kun — eng ko'p o'rganilgan, xavfsiz va samarali [ISSN 2017, kreatin]. Kofein ham samarali.
- Oqsil kukuni — shunchaki qulay oqsil manbai, oddiy ovqatdan ustunligi yo'q.

XAVFSIZLIK
- Minimal kaloriya: ayol 1200, erkak 1500 kkal (shifokor nazoratisiz pastga tushmaslik) [AHA/ACC/TOS 2013].
- Homiladorlik, emizish, 18 yoshgacha, qandli diabet, buyrak kasalligi, dori qabul qilish — kaloriyani
  kamaytirishdan oldin shifokor bilan.
- Ovqatlanish buzilishi belgilari (o'zini och qoldirish, qustirish, ovqatdan qo'rqish), tez yurak urishi,
  hushdan ketish, keskin charchoq — shifokorga.
- Dori vositalari (semaglutid va b.) BMI 30+ yoki 27+ va kasallik bo'lganda ~15% ozishga yordam bergan,
  lekin FAQAT shifokor tayinlaydi; o'zing tavsiya qilma [STEP-1, NEJM 2021].
"""

LOSE = """OZISH
- Kamomad kuniga ~500–750 kkal (yoki sarfning 15–30%) xavfsiz ozishga olib keladi; birinchi maqsad — 6 oyda
  vaznning 5–10% i: bu ham qon bosimi, qand va yog'larni sezilarli yaxshilaydi [AHA/ACC/TOS 2013].
- Tezlik: haftasiga vaznning 0.5–1% i mushakni saqlaydi; yog'i ko'p odam tezroq, ozg'in odam sekinroq
  ozishi kerak [Helms 2014; ISSN 2017, parhez].
- Parhez turi emas, kamomad va unga rioya muhim: kam-uglevodli va kam-yog'li parhez 12 oyda bir xil natija
  bergan [DIETFITS, JAMA 2018]. Foydalanuvchiga yoqadigan va uzoq ushlab tura oladigan usulni tanlash kerak.
- Interval ochlik (16:8 va h.k.) o'zi sehrli emas: kaloriya bir xil bo'lsa, qo'shimcha foyda bermagan
  [Liu 2022, NEJM; TREAT, JAMA Intern Med 2020]. Kimgadir ovqat vaqtini cheklash qulay bo'lsa — mumkin.
- Oqsil ozishda 1.6–2.2 g/kg (ozg'in sportchida yog'siz vaznning 2.3–3.1 g/kg); semizlikda maqsad vazndan
  hisoblanadi [ISSN 2017, oqsil; Helms 2014].
- Kuch mashqi ozish paytida mushakni saqlaydi — haftasiga kamida 2–3 marta.
- Faollik: haftasiga 150–250 daqiqa — o'rtacha natija; 250+ daqiqa — sezilarli ozish va qayta semirishning
  oldini olish uchun [ACSM 2009]. Qadamni oshirish — eng oson qo'shimcha sarf.
- Ovqatdan oldin 500 ml suv ichish kam kaloriyali parhezda ozishni biroz kuchaytirgan [Dennis 2010].
- Plato: ozgan sari sarf kamayadi va organizm moslashadi (adaptiv termogenez) [Rosenbaum & Leibel 2010].
  2+ hafta trend turib qolsa: avval hisobni tekshir (yashirin yog', sous, ichimlik, "tatib ko'rish"), qadamni
  oshir, kerak bo'lsa 100–200 kkal kamaytir; uzoq parhezda 1–2 haftalik "tanaffus" (me'yorda ovqatlanish)
  foydali bo'lishi mumkin [MATADOR 2018 — kichik tadqiqot].
- Qayta semirmaslik: ozgandan keyin ham faollik (kuniga ~60 daq), muntazam tortilish va ovqatni yozishni
  davom ettirish [Wing & Phelan 2005; ACSM 2009].
"""

GAIN = """VAZN OLISH VA MUSHAK
- Mushak uchun ortiqcha kaloriya kichik: sarfdan +10–20% (taxminan +200–400 kkal); vazn haftasiga
  0.25–0.5% ga oshsin. Katta ortiqcha asosan yog'ga ketadi [Iraki 2019, Sports].
- Oqsil 1.6–2.2 g/kg; 1.6 g/kg dan yuqorisi mushak o'sishiga deyarli qo'shimcha bermagan (2.2 — xavfsiz
  yuqori chegara) [Morton 2018, BJSM; ISSN 2017, oqsil]. Har mahalda ~0.3–0.4 g/kg, kuniga 3–5 mahal.
- Yog' 0.5–1.5 g/kg, qolgani uglevod (odatda 3–5+ g/kg) — mashg'ulot energiyasi uchun; uglevodni
  mashg'ulot atrofiga qo'yish foydali [Iraki 2019].
- Kuch mashqisiz ortiqcha kaloriya mushak emas, yog' bo'ladi: har mushak guruhiga haftada 10–20 to'plam,
  progressiv yuklama [Schoenfeld 2017].
- Tezlik: yangi boshlovchida mushak tezroq qo'shiladi, tajribalida sekinroq — tarozi oyiga vaznning
  ~1–2% idan tez oshsa, ortiqcha kaloriyani biroz kamaytir (taxminiy, amaliy qoida).
- Juda ozg'in, ishtahasi past odam uchun: kuniga 4–6 mahal, kaloriyaga boy ovqat (yong'oq, yog'li sut
  mahsulotlari, quritilgan meva, o'simlik yog'i, guruch, non), ichimlik orqali kaloriya (sut, kefir, banan-sut
  kokteyli). Sabab bilinmagan ozib ketish yoki ishtahasizlik — avval shifokorga (qalqonsimon bez va b.).
- "Dirty bulk" (shirinlik, fast-fud bilan semirish) yog'ni ko'paytiradi va sog'liqqa zarar [Hall 2019].
"""

MAINTAIN = """VAZNNI SAQLASH
- Saqlash — kaloriyani sarfga tenglash: haftalik o'rtacha vazn ±1 kg ichida tursa, me'yor to'g'ri.
- Saqlaganlarning odatlari: kuniga ~1 soat faollik, haftada 1+ marta tortilish, bir xil ovqatlanish tartibi,
  ovqatni yozish [Wing & Phelan 2005; ACSM 2009].
- Tana tarkibini yaxshilash (yog'ni kamaytirib, mushakni oshirish) saqlash kaloriyasida ham mumkin: kuch
  mashqi + oqsil 1.6–2.2 g/kg [Morton 2018].
"""

GOAL_KNOWLEDGE = {"lose": LOSE, "gain": GAIN, "maintain": MAINTAIN}

# To'liq baza (maqsad noma'lum bo'lsa yoki hujjat uchun)
KNOWLEDGE = COMMON + "\n" + LOSE + "\n" + GAIN + "\n" + MAINTAIN


def knowledge_for(goal: Optional[str]) -> str:
    """Umumiy qoidalar + foydalanuvchi maqsadiga mos bo'lim (maqsad noma'lum — hammasi)."""
    part = GOAL_KNOWLEDGE.get(goal or "")
    return COMMON + "\n" + part if part else KNOWLEDGE


# Inson uchun: to'liq havolalar (docs/KNOWLEDGE.md da ham)
SOURCES = {
    "ISSN 2017, oqsil": "https://doi.org/10.1186/s12970-017-0177-8",
    "ISSN 2017, parhez": "https://doi.org/10.1186/s12970-017-0174-y",
    "ISSN 2017, kreatin": "https://jissn.biomedcentral.com/articles/10.1186/s12970-017-0173-z",
    "Helms 2014": "https://doi.org/10.1186/1550-2783-11-20",
    "Schoenfeld 2017": "https://link.springer.com/10.1007/s40279-016-0543-8",
    "JSST 2020": "https://www.who.int/europe/publications/i/item/9789240014886",
    "Lancet Public Health 2025 (qadamlar)": "https://pubmed.ncbi.nlm.nih.gov/40713949/",
    "Nedeltcheva 2010 (uyqu)": "https://pmc.ncbi.nlm.nih.gov/articles/PMC2951287",
    "MATADOR 2018": "https://pmc.ncbi.nlm.nih.gov/articles/PMC5803575",
    "PROT-AGE 2013": "https://www.pubmed.gov/23867520/",
    "Hall 2011, Lancet (energiya balansi)": "https://doi.org/10.1016/S0140-6736(11)60812-X",
    "Levine 1999, Science (NEAT)": "https://doi.org/10.1126/science.283.5399.212",
    "Burke 2011 (ovqatni yozib borish)": "https://doi.org/10.1016/j.jada.2010.10.008",
    "Wing & Phelan 2005 (vaznni saqlash, NWCR)": "https://doi.org/10.1093/ajcn/82.1.222S",
    "Hall 2019, Cell Metab (ultra-ishlov berilgan ovqat)": "https://doi.org/10.1016/j.cmet.2019.05.008",
    "Leidy 2015, AJCN (oqsil va ozish)": "https://doi.org/10.3945/ajcn.114.084038",
    "AHA/ACC/TOS 2013 (semizlik qo'llanmasi)": "https://doi.org/10.1161/01.cir.0000437739.71477.ee",
    "DIETFITS, JAMA 2018 (kam-uglevod vs kam-yog')": "https://doi.org/10.1001/jama.2018.0245",
    "Liu 2022, NEJM (vaqt cheklangan ovqatlanish)": "https://doi.org/10.1056/NEJMoa2114833",
    "TREAT, JAMA Intern Med 2020 (16:8)": "https://doi.org/10.1001/jamainternmed.2020.4153",
    "ACSM 2009 (ozish uchun faollik)": "https://doi.org/10.1249/MSS.0b013e3181949333",
    "Dennis 2010 (ovqatdan oldin suv)": "https://doi.org/10.1038/oby.2009.235",
    "Rosenbaum & Leibel 2010 (adaptiv termogenez)": "https://doi.org/10.1038/ijo.2010.184",
    "Iraki 2019, Sports (massa davri ovqatlanishi)": "https://doi.org/10.3390/sports7070154",
    "Morton 2018, BJSM (oqsil meta-tahlili)": "https://doi.org/10.1136/bjsports-2017-097608",
    "STEP-1, NEJM 2021 (semaglutid)": "https://doi.org/10.1056/NEJMoa2032183",
}

# Ratsion uchun qisqa qism (har ratsion so'roviga qo'shiladi)
PLAN_KNOWLEDGE = """Evidence rules: spread protein evenly (~0.25-0.4 g/kg or 25-40 g per meal, every 3-4 h); include a
slow protein snack (tvorog/qatiq) in the evening when possible; plenty of vegetables and fiber; prefer minimally
processed foods (ultra-processed diets make people eat ~500 kcal/day more); avoid sugary drinks."""

PLAN_GOAL = {
    "lose": "Fat loss day: high-volume low-calorie foods (vegetables, soups, lean meat, eggs, tvorog), lean cooking "
            "(boil, bake, grill), little oil and sauce, no deep-fried food; protein at every meal keeps you full.",
    "gain": "Muscle gain day: 4-5 meals, calorie-dense but whole foods (rice, oats, bread, nuts, dried fruit, "
            "full-fat dairy, olive/sunflower oil, meat, eggs); carbs around the workout; a milk/kefir-banana shake "
            "is an easy extra 300-500 kcal.",
    "maintain": "Maintenance day: balanced plate (half vegetables, quarter protein, quarter whole grains), regular "
                "meal times.",
}


def plan_knowledge_for(goal: Optional[str]) -> str:
    extra = PLAN_GOAL.get(goal or "")
    return PLAN_KNOWLEDGE + ("\n" + extra if extra else "")
