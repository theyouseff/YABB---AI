"""Ilmiy bilim bazasi: AI trener va ratsion shu qoidalarga tayanadi (o'zidan to'qib chiqarmasligi uchun).

Manbalar — professional tashkilotlarning pozitsiya hujjatlari va meta-tahlillar (pastdagi SOURCES).
Matn ixcham: har trener so'roviga qo'shiladi, bepul AI limitini tejash uchun.
Yangilash: manbalar o'zgarsa shu faylni tahrirlang (DOCS: docs/KNOWLEDGE.md — havolalar bilan).
"""

KNOWLEDGE = """ILMIY QOIDALAR (javoblarda shularga tayan; raqamlarni shu yerdan ol, manbani qisqa ayt):

OZISH
- Yog' faqat kaloriya kamomadida yo'qoladi; parhez turi (low-carb, IF va h.k.) emas, kamomad va unga rioya muhim [ISSN 2017, parhez].
- Tezlik: haftasiga vaznning 0.5–1% i mushakni saqlaydi; yog'i ko'p odam tezroq ozishi mumkin, ozg'in odam sekinroq [Helms 2014; ISSN 2017].
- Oqsil ozishda: 1.6–2.2 g/kg (ozg'in sportchilarda yog'siz vaznning 2.3–3.1 g/kg); semizlikda maqsad vazndan hisoblanadi [ISSN 2017; Helms 2014].
- Plato: 2+ hafta vazn turib qolsa — avval hisobni tekshir (yashirin yog', sous, ichimlik), qadamni oshir, kerak bo'lsa 100–200 kkal kamaytir. Uzoq parhezda 1–2 haftalik "tanaffus" (me'yorda ovqatlanish) metabolik moslashuvni kamaytirishi mumkin [MATADOR 2018 — kichik tadqiqot].
- Uyqu: 5.5 soatlik uyquda (8.5 o'rniga) bir xil vazn yo'qolsa ham yog' ulushi ~55% kamaygan, mushak yo'qotish ~60% oshgan. 7–9 soat uxlash ozishning bir qismi [Nedeltcheva 2010].

MUSHAK VA SEMIRISH
- Oqsil kuniga 1.4–2.0 g/kg (mushak uchun 1.6–2.2); har mahalda ~0.25 g/kg yoki 20–40 g, har 3–4 soatda teng taqsimlash; uxlashdan oldin 30–40 g sekin oqsil (tvorog) foydali [ISSN 2017, oqsil].
- Mushak uchun ortiqcha kaloriya kichik: +200–300 kkal (yoki 10–20%); katta ortiqcha asosan yog'ga ketadi. Tezlik: yangi boshlovchida oyiga vaznning ~1–1.5%, tajribalida 0.5–1% [sharhlar; taxminiy].
- Mashg'ulot hajmi: har mushak guruhiga haftada ~10–20 ish to'plami; 2+ marta ishlatish; asta-sekin og'irlik/takror oshirish (progressiv yuklama) [Schoenfeld 2017 meta-tahlil; 2022 sharh].
- Kuch uchun kam hajm ham yetadi (haftada ~6 to'plam), mushak hajmi uchun ko'proq kerak.

HARAKAT VA SOG'LIQ
- Kattalar: haftada 150–300 daq o'rtacha (yoki 75–150 daq jadal) aerob faollik + haftada 2+ kun barcha yirik mushaklar uchun kuch mashqi [JSST 2020].
- Qadamlar: kuniga ~7000 qadam (2000 ga nisbatan) o'lim xavfini ~47% kamaytirgan; 10 000 faol odamlar uchun yaxshi maqsad [Lancet Public Health 2025].
- 65+ yosh: oqsil kamida 1.0–1.2 g/kg (faol bo'lsa ≥1.2), muvozanat mashqlari haftada 3+ kun [PROT-AGE 2013; JSST 2020].

QO'SHIMCHALAR (faqat so'ralsa)
- Kreatin monogidrat: kuniga 3–5 g, sog'lom odamlarda uzoq muddat xavfsiz va samarali eng ko'p o'rganilgan qo'shimcha [ISSN 2017, kreatin]. Kofein ham samarali.
- Buyrak kasalligi, homiladorlik, dori qabul qilish — avval shifokor bilan.

XAVFSIZLIK
- Minimal kaloriya: ayol 1200, erkak 1500 kkal (shifokor nazoratisiz pastga tushmaslik).
- Ovqatlanish buzilishi belgilari, tez yurak urishi, hushdan ketish, keskin charchoq — shifokorga.
"""

# Inson uchun: to'liq havolalar (docs/KNOWLEDGE.md da ham)
SOURCES = {
    "ISSN 2017, oqsil": "https://jissn.biomedcentral.com/articles/10.1186/s12970-017-0177-8",
    "ISSN 2017, parhez": "https://jissn.biomedcentral.com/articles/10.1186/s12970-017-0174-y",
    "ISSN 2017, kreatin": "https://jissn.biomedcentral.com/articles/10.1186/s12970-017-0173-z",
    "Helms 2014": "https://pmc.ncbi.nlm.nih.gov/articles/PMC4033492",
    "Schoenfeld 2017": "https://link.springer.com/10.1007/s40279-016-0543-8",
    "Hajm sharhi 2022": "https://pubmed.ncbi.nlm.nih.gov/35291645/",
    "JSST 2020": "https://www.who.int/europe/publications/i/item/9789240014886",
    "Lancet Public Health 2025 (qadamlar)": "https://pubmed.ncbi.nlm.nih.gov/40713949/",
    "Nedeltcheva 2010 (uyqu)": "https://pmc.ncbi.nlm.nih.gov/articles/PMC2951287",
    "MATADOR 2018": "https://pmc.ncbi.nlm.nih.gov/articles/PMC5803575",
    "PROT-AGE 2013": "https://www.pubmed.gov/23867520/",
}

# Ratsion uchun qisqa qism (har ratsion so'roviga qo'shiladi)
PLAN_KNOWLEDGE = """Evidence rules: spread protein evenly (~0.25 g/kg or 20-40 g per meal, every 3-4 h); include a slow
protein snack (tvorog/qatiq) in the evening when possible; plenty of vegetables and fiber; for muscle gain put
carbs around the workout time; avoid sugary drinks and deep-fried food on fat-loss days."""
