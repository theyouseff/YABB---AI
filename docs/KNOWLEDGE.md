# AI trener bilim bazasi: manbalar

AI trener va ratsion `backend/app/knowledge.py` dagi qoidalarga tayanadi. Har bir foydalanuvchiga **umumiy qism**
va uning maqsadiga mos bo'lim (ozish, vaznni saqlash yoki vazn olish) beriladi. Manbalar professional
tashkilotlarning pozitsiya hujjatlari, klinik qo'llanmalar, randomizatsiyalangan tadqiqotlar va meta-tahlillardan
olingan. Har bir DOI doi.org va Crossref orqali tekshirilgan (2026-11 holatiga).

## Umumiy
| Mavzu | Asosiy xulosa | Manba |
|---|---|---|
| Energiya balansi | "7700 kkal = 1 kg" faqat boshlanishi uchun to'g'ri; vazn kamaygan sari sarf ham kamayadi | [Hall et al., Lancet (2011)](https://doi.org/10.1016/S0140-6736(11)60812-X) |
| Kundalik harakat (NEAT) | Kimning ko'p, kimning kam semirishini ko'p jihatdan belgilaydi | [Levine et al., Science (1999)](https://doi.org/10.1126/science.283.5399.212) |
| Ovqatni yozib borish | Ozish bilan eng barqaror bog'liq odat | [Burke et al. (2011)](https://doi.org/10.1016/j.jada.2010.10.008) |
| Ultra-ishlov berilgan ovqat | Bunday ovqatda kuniga ~500 kkal ko'p yeyiladi | [Hall et al., Cell Metab (2019)](https://doi.org/10.1016/j.cmet.2019.05.008) |
| Oqsil va to'yish | Har mahalda 25–30 g oqsil to'q tutadi va mushakni saqlaydi | [Leidy et al., AJCN (2015)](https://doi.org/10.3945/ajcn.114.084038) |
| Uyqu | Kam uyquda yog' o'rniga ko'proq mushak yo'qoladi | [Nedeltcheva et al. (2010)](https://pmc.ncbi.nlm.nih.gov/articles/PMC2951287) |
| Mashg'ulot hajmi | Har mushak guruhiga haftada ~10–20 to'plam | [Schoenfeld et al. (2017)](https://link.springer.com/10.1007/s40279-016-0543-8) |
| Faollik | Haftada 150–300 daq + 2 kun kuch mashqi | [JSST/WHO (2020)](https://www.who.int/europe/publications/i/item/9789240014886) |
| Qadamlar | ~7000 qadam/kun o'lim xavfini sezilarli kamaytiradi | [Lancet Public Health (2025)](https://pubmed.ncbi.nlm.nih.gov/40713949/) |
| Kreatin | 3–5 g/kun, xavfsiz va samarali | [ISSN (2017)](https://jissn.biomedcentral.com/articles/10.1186/s12970-017-0173-z) |
| Dori vositalari | Semaglutid ~15% ozishga yordam bergan, faqat shifokor tayinlaydi | [STEP-1, NEJM (2021)](https://doi.org/10.1056/NEJMoa2032183) |

## Ozish
| Mavzu | Asosiy xulosa | Manba |
|---|---|---|
| Kamomad va maqsad | 500–750 kkal/kun; 6 oyda vaznning 5–10% i; ayol ≥1200, erkak ≥1500 kkal | [AHA/ACC/TOS Guideline (2013)](https://doi.org/10.1161/01.cir.0000437739.71477.ee) |
| Tezlik | Haftasiga vaznning 0.5–1% i | [Helms et al., JISSN (2014)](https://doi.org/10.1186/1550-2783-11-20), [ISSN Diets (2017)](https://doi.org/10.1186/s12970-017-0174-y) |
| Parhez turi | Kam-uglevod va kam-yog' 12 oyda bir xil natija | [DIETFITS, JAMA (2018)](https://doi.org/10.1001/jama.2018.0245) |
| Interval ochlik | Kaloriya teng bo'lsa, qo'shimcha foyda yo'q | [Liu et al., NEJM (2022)](https://doi.org/10.1056/NEJMoa2114833), [TREAT, JAMA IM (2020)](https://doi.org/10.1001/jamainternmed.2020.4153) |
| Faollik | 150–250 daq/hafta o'rtacha natija beradi, 250+ daq sezilarli ozish va qayta semirmaslik uchun | [ACSM Position Stand (2009)](https://doi.org/10.1249/MSS.0b013e3181949333) |
| Ovqatdan oldin suv | 500 ml suv ozishni biroz kuchaytirgan | [Dennis et al., Obesity (2010)](https://doi.org/10.1038/oby.2009.235) |
| Plato | Ozgan sari organizm moslashadi (adaptiv termogenez) | [Rosenbaum & Leibel, IJO (2010)](https://doi.org/10.1038/ijo.2010.184) |
| Parhez tanaffusi | 2 haftalik tanaffuslar foydali bo'lishi mumkin | [MATADOR (2018)](https://pmc.ncbi.nlm.nih.gov/articles/PMC5803575) |
| Vaznni saqlash | Kuniga ~1 soat faollik, tortilish, bir xil ovqatlanish | [Wing & Phelan, AJCN (2005)](https://doi.org/10.1093/ajcn/82.1.222S) |

## Vazn olish va mushak
| Mavzu | Asosiy xulosa | Manba |
|---|---|---|
| Ortiqcha kaloriya | +10–20%, vazn haftasiga 0.25–0.5% oshsin; yog' 0.5–1.5 g/kg, uglevod 3–5+ g/kg | [Iraki et al., Sports (2019)](https://doi.org/10.3390/sports7070154) |
| Oqsil | 1.6 g/kg dan keyin qo'shimcha foyda deyarli yo'q (2.2 g/kg yuqori chegara) | [Morton et al., BJSM (2018)](https://doi.org/10.1136/bjsports-2017-097608), [ISSN Protein (2017)](https://doi.org/10.1186/s12970-017-0177-8) |
| Keksalar | 65+ yoshda oqsil ≥1.0–1.2 g/kg | [PROT-AGE (2013)](https://www.pubmed.gov/23867520/) |

Yangilash: yangi qo'llanma yoki meta-tahlil chiqsa, `backend/app/knowledge.py` (va `SOURCES`) hamda shu jadvalni yangilang.
