# Kaloriya AI — Telegram Mini App

Ovqatni rasmga olasiz → AI taniydi, kaloriya va BJU ni hisoblaydi → bugungi ro'yxatga o'zi saqlaydi.

## Tuzilma
- `backend/app/ai/` — ovqatni tanish: Gemini (asosiy) → Groq → OpenRouter (zaxira)
- `backend/app/api/` — Mini App uchun API (FastAPI)
- `backend/app/bot/` — Telegram bot (aiogram): rasm → avtomatik saqlash, /bugun, /maqsad
- `backend/app/services.py` — API va bot ishlatadigan umumiy mantiq
- `backend/app/models.py` — baza jadvallari: `users`, `meals`, `ai_logs`
- `backend/migrations/` — Alembic migratsiyalar
- `backend/scripts/` — sinov skriptlari
- `frontend/` — Mini App (React + Vite): Bugun, Tarix, Sozlamalar ekranlari

## API
Har so'rovda `Authorization: tma <initData>` (Telegram Mini App beradi).

| Yo'l | Nima qiladi |
|---|---|
| `GET /api/me`, `PATCH /api/me` | Profil, kunlik kaloriya maqsadi, vaqt zonasi |
| `POST /api/recognize` | Rasm (`photo`) → ovqatlar, 100 g qiymatlar, taxminiy gramm |
| `GET /api/meals?day=` | Kunlik ovqatlar ro'yxati |
| `POST /api/meals` | Ovqat saqlash (gramm + 100 g qiymatlar → server hisoblaydi) |
| `PATCH/DELETE /api/meals/{id}` | Grammni o'zgartirish / o'chirish |
| `GET /api/stats/day?day=` | Kunlik jami + maqsad |
| `GET /api/stats/week` | Oxirgi 7 kun |
| `PUT /api/profile`, `POST /api/profile/preview` | Anketa: bo'y, vazn, maqsad → kunlik me'yor |
| `GET /api/plan/today` | Bugungi ratsion (birinchi so'rovda AI tuzadi, keyin saqlangan) |
| `POST /api/plan/today/regenerate` | Boshqa variant (kuniga 3 marta) |
| `POST /api/plan/today/meals/{i}/eat` | "Yedim" — ovqat bugungi hisobga qo'shiladi |
| `GET/POST/DELETE /api/chat` | AI trener bilan suhbat (profil, bugungi ovqatlar va ratsionni biladi) |

## Ishga tushirish (lokal)
1. `.env` faylini to'ldiring (`.env.example` dan nusxa).
2. ```bash
   cd backend
   python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
   .venv/bin/alembic upgrade head
   ```
3. Server + bot: `APP_ENV=dev BOT_MODE=polling DEV_USER_ID=1 .venv/bin/uvicorn app.main:app`
   → Telegram'da botga rasm yuboring; http://localhost:8000/api/docs — API'ni brauzerda sinash
4. Kalitlarni tekshirish: `.venv/bin/python -m scripts.check_models`
5. Rasm bilan sinash: `.venv/bin/python -m scripts.recognize samples/ --compare`
6. Testlar: `.venv/bin/pytest`

## Baza o'zgarganda
```bash
.venv/bin/alembic revision --autogenerate -m "nima o'zgardi"
.venv/bin/alembic upgrade head
```

## Bot
| Buyruq | Nima qiladi |
|---|---|
| rasm yuborish | AI taniydi va bugungi ro'yxatga **o'zi saqlaydi** |
| ✏️ tugma | Grammni tuzatish |
| 🗑 tugma | O'chirish |
| `/bugun` | Bugungi ovqatlar va jami kaloriya |
| `/ratsion` | Bugungi ovqatlanish rejasi, ✅ Yedim va 🔄 Boshqa variant tugmalari |
| istalgan matn, `/trener` | AI trenerga savol |
| `/maqsad 2200` | Kunlik maqsad |

Rejimlar (`BOT_MODE`): `polling` — noutbukda sinash; `webhook` — serverda (`WEBHOOK_BASE_URL=https://...`).

## Mini App (frontend)
```bash
cd frontend
npm install
npm run build      # frontend/dist — backend uni http://localhost:8000/ da o'zi tarqatadi
npm run dev        # ishlab chiqish: http://localhost:5173 (API backend'ga proksi qilinadi)
```
Telegram ichida ochish uchun HTTPS manzil kerak — serverga joylagach `.env` ga `WEBAPP_URL=https://...` yoziladi.
Brauzerda Telegram'siz sinash: backend'ni `APP_ENV=dev DEV_USER_ID=<telegram_id>` bilan ishga tushiring.

## Serverga joylash (24/7)

Mini App — Vercel'da (https://yabb-ai.vercel.app). Backend + bot — **Render + Neon** (bepul, `render.yaml`,
rasmlar bazada) yoki o'z serveringizda (Docker Compose + Caddy, `deploy/`). Batafsil: [DEPLOY.md](DEPLOY.md).

## Shtrix kod bazasi
Qidiruv tartibi: o'z bazamiz → Open Food Facts (jonli) → AI internetdan qidiradi (Groq `browser_search`) va
qadoq rasmidan taniydi → foydalanuvchi yorlig'ini AI o'qiydi. Topilgan har bir mahsulot bazaga yoziladi.

Tayyor baza `backend/data/barcodes_off.csv.gz` — O'zbekiston va qo'shni bozorlar mahsulotlari, faqat ozuqaviy
qiymati to'liq va o'zaro mos yozuvlar. Server ishga tushganda o'zi yuklanadi (fayl o'zgarsa — qayta).
Yangilash:
```bash
cd backend && .venv/bin/python -m scripts.build_barcode_seed
```
Ma'lumot: © Open Food Facts mualliflari, [ODbL](https://opendatacommons.org/licenses/odbl/1-0/) litsenziyasi.

## Xavfsizlik
- **Kirish:** har so'rovda Telegram `initData` imzosi (HMAC-SHA256, 24 soat muddat) tekshiriladi. Dev rejimidagi
  Telegram'siz kirish serverda (`RENDER` yoki `KALORIYA_SERVER` o'zgaruvchisi bo'lsa) hech qachon yoqilmaydi.
- **Kamera va rasm yuklash:** faqat haqiqiy rasm formatlari qabul qilinadi (fayl imzosi bo'yicha). Rasm bombasidan
  himoya bor (40 MP / 12 000 px chegara). Barcha metama'lumotlar (EXIF: GPS joylashuv, telefon modeli) o'chiriladi.
  Fayl hajmi chegaralangan va katta so'rov tanasi o'qilmasdan rad etiladi. Ilova orqa fonga o'tsa, kamera o'chadi.
- **AI:** rasmdagi, izohdagi va veb-sahifadagi yozuv buyruq emas, ma'lumot sifatida ko'riladi (prompt injection'dan
  himoya). Natija JSON sxema va qiymat chegaralari bilan tekshiriladi.
- **Tezlik cheklovi:** AI so'rovlari foydalanuvchi bo'yicha daqiqasiga cheklangan (`app/security.py`), kunlik
  limitlar bunga qo'shimcha.
- **Sarlavhalar:** Mini App'da CSP (faqat o'z skriptlari, Telegram SDK va API), `Permissions-Policy` (kamera faqat
  ilovaning o'ziga), `nosniff` va HSTS. API'da `X-Frame-Options: DENY`. Ovqat rasmlari ommaviy keshlarda saqlanmaydi.
