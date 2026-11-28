# Serverga joylash (24/7)

Ikki yo'l bor. Kod ikkalasiga ham tayyor.

| | A. Render + Neon (bepul, kartasiz) | B. O'z serveringiz (VPS / Oracle / Google) |
|---|---|---|
| Narx | 0$ | 0–5$/oy (karta yoki to'lov kerak) |
| Server | 512 MB, kuchsizroq | 1 GB+ |
| Rasmlar | bazada (`MEDIA_STORAGE=db`) | diskda |
| Fayl | [`render.yaml`](render.yaml) | [`deploy/`](deploy/) (Docker Compose + Caddy) |

Mini App ikkala holatda ham **Vercel**da: https://yabb-ai.vercel.app (`frontend/`, GitHub'dan avtomatik yangilanadi).

---

## A. Render + Neon (hozirgi tanlov)

### 1. Neon — bepul PostgreSQL
1. https://console.neon.tech → **Sign up with GitHub**.
2. **Create project**: nom `yabb-ai`, Postgres versiyasi 16/17, region **AWS Europe Central 1 (Frankfurt)**.
3. **Connect** tugmasi → **Connection pooling** ni **o'chiring** (Direct connection) → manzilni nusxalang:
   `postgresql://...@ep-....eu-central-1.aws.neon.tech/neondb?sslmode=require`

### 2. Render — backend + bot
1. https://dashboard.render.com → **Sign up with GitHub** (karta so'ralmaydi).
2. **New → Blueprint** → `theyouseff/YABB---AI` repo → Render `render.yaml` ni o'qiydi.
3. Maxfiy qiymatlarni kiriting: `DATABASE_URL` (Neon), `BOT_TOKEN`, `GEMINI_API_KEY`, `GROQ_API_KEY`,
   `OPENROUTER_API_KEY` (`PEXELS_API_KEY` — ixtiyoriy, bo'sh qoldirsa bo'ladi).
4. **Apply**. Build ~5 daqiqa. Tayyor manzil: `https://yabb-ai-api.onrender.com`
   (`/api/health` → `{"ok":true}`).

Ishga tushganda server o'zi: baza jadvallarini yaratadi, Telegram webhook'ini o'rnatadi, bot menyusiga
**Ilova** tugmasini qo'yadi.

### 3. Vercel — backend manzilini ulash
Vercel → `yabb-ai` → **Settings → Environment Variables**: `VITE_API_URL` = `https://yabb-ai-api.onrender.com`
→ **Deployments → Redeploy**.

### 4. Uxlab qolmasligi uchun — cron-job.org
Render bepul serveri 15 daqiqa so'rov kelmasa uxlaydi (keyingi javob ~1 daqiqa kechikadi).
https://cron-job.org → bepul ro'yxatdan o'tish → **Create cronjob**:
URL `https://yabb-ai-api.onrender.com/api/health`, har **10 daqiqada**.

### Cheklovlar (bepul tarif)
- Render: 512 MB RAM, oyiga 750 soat (bitta server 24/7 ga yetadi).
- Neon: 0.5 GB baza. Ovqat rasmi ~30 KB, taom rasmi ~80 KB → bir necha o'n foydalanuvchiga bir necha oy.
- Kod `main` ga push qilinsa — Render va Vercel o'zi yangilanadi.

⚠️ Server ishga tushgach noutbukda `BOT_MODE=polling` bilan **ishga tushirmang**: polling serverning
webhook'ini o'chirib qo'yadi. Lokal sinov uchun `BOT_MODE=off`. Adashib ishga tushirsangiz — Render'da
**Manual Deploy → Restart** qiling (webhook qayta o'rnatiladi).

---

## B. O'z serveringiz (Docker)

Ubuntu server (Oracle Always Free, Google e2-micro, istalgan VPS), 80/443 portlar ochiq:

```bash
SSH_KEY=~/Downloads/ssh-key.key ./deploy/deploy.sh ubuntu@SERVER_IP https://yabb-ai.vercel.app
```

Skript: `.env` dan `deploy/.env` yasaydi (Postgres paroli tasodifiy, domen `IP.sslip.io`), Docker o'rnatadi,
portlarni ochadi, swap qo'shadi, `docker compose up -d --build` qiladi va `https://<IP>.sslip.io/api/health` ni
tekshiradi. Keyin Vercel'da `VITE_API_URL=https://<IP>.sslip.io`.

```bash
# Loglar / qayta ishga tushirish / baza zaxirasi
ssh -i KEY ubuntu@IP 'cd kaloriya/deploy && sudo docker compose logs -f --tail=100 app'
ssh -i KEY ubuntu@IP 'cd kaloriya/deploy && sudo docker compose restart app'
ssh -i KEY ubuntu@IP 'cd kaloriya/deploy && sudo docker compose exec -T db pg_dump -U kaloriya kaloriya' > backup.sql
```
