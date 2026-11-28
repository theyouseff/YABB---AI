# Serverga joylash (24/7)

Bot va API **Oracle Cloud**ning bepul serverida (Docker: PostgreSQL + backend + Caddy HTTPS) ishlaydi.
Mini App esa **Vercel**da turadi (GitHub'dan avtomatik yangilanadi).

```
Telegram ──webhook──▶ https://<IP>.sslip.io  (Oracle: Caddy → backend → PostgreSQL, rasmlar diskda)
Mini App (https://<loyiha>.vercel.app) ──API──▶ https://<IP>.sslip.io/api
```

## 1. Oracle Cloud serveri (bir marta)

1. https://cloud.oracle.com → **Sign up** (Always Free). Karta faqat shaxsni tasdiqlash uchun so'raladi,
   bepul resurslar uchun pul yechilmaydi.
2. **Compute → Instances → Create instance**:
   - Image: **Ubuntu 24.04** (yoki 22.04)
   - Shape: **VM.Standard.A1.Flex** (Ampere, 1–4 OCPU, 6–24 GB RAM — bepul).
     Agar "Out of capacity" desa — **VM.Standard.E2.1.Micro** (1 GB, ham bepul).
   - **Add SSH keys → Generate a key pair → Save private key** (fayl `ssh-key-....key` yuklanadi).
   - **Create**. Bir-ikki daqiqada **Public IP address** chiqadi.
3. Portlarni ochish: instance sahifasida **Subnet → Default Security List → Add Ingress Rules**:
   - Source CIDR `0.0.0.0/0`, TCP, Destination port **80**
   - Source CIDR `0.0.0.0/0`, TCP, Destination port **443**

## 2. Backend'ni serverga joylash (noutbukdan, bitta buyruq)

```bash
chmod 600 ~/Downloads/ssh-key-*.key
SSH_KEY=~/Downloads/ssh-key-XXXX.key ./deploy/deploy.sh ubuntu@SERVER_IP https://LOYIHA.vercel.app
```

Skript o'zi:
- `.env` dagi kalitlardan `deploy/.env` yasaydi (Postgres paroli tasodifiy, domen `IP.sslip.io`);
- serverga Docker o'rnatadi, 80/443 portlarni ochadi, swap qo'shadi;
- `docker compose up -d --build` — baza sxemasi avtomatik yangilanadi, HTTPS avtomatik olinadi;
- oxirida `https://<IP>.sslip.io/api/health` ni tekshiradi.

Kod o'zgarganda — **xuddi shu buyruqni** qayta ishga tushiring.

## 3. Mini App — Vercel

1. Kod GitHub'da bo'lishi kerak (private repo bo'lishi mumkin).
2. https://vercel.com → **Add New → Project → Import** shu repo.
3. **Root Directory: `frontend`** (Framework: Vite avtomatik aniqlanadi).
4. **Environment Variables**: `VITE_API_URL` = `https://<IP>.sslip.io` (2-qadam oxirida chiqqan manzil).
5. **Deploy** → `https://LOYIHA.vercel.app` manzil chiqadi.
6. Agar bu manzil 2-qadamda berilganidan boshqacha bo'lsa — 2-qadamni yangi manzil bilan qayta ishga tushiring
   (bot tugmasi va CORS shu manzilga sozlanadi).

## 4. Telegram

Backend ishga tushganda o'zi: webhook'ni o'rnatadi, buyruqlar ro'yxatini va **"Ilovani ochish"** menyu tugmasini
(`WEBAPP_URL`) sozlaydi. Qo'shimcha: @BotFather → `/mybots` → bot → **Bot Settings → Configure Mini App** →
Vercel manzili (ixtiyoriy, `t.me/bot/app` havolasi uchun).

⚠️ Server ishga tushgach noutbukda `BOT_MODE=polling` bilan **ishga tushirmang**: polling serverning
webhook'ini o'chirib qo'yadi va bot noutbukka "ko'chib" ketadi. Lokal sinov uchun `BOT_MODE=off`
(yoki boshqa test bot tokeni) ishlating. Adashib ishga tushirsangiz — `deploy.sh` ni qayta ishga tushiring.

## Kundalik ishlar

```bash
# Loglar
ssh -i KEY ubuntu@IP 'cd kaloriya/deploy && sudo docker compose logs -f --tail=100 app'
# Qayta ishga tushirish
ssh -i KEY ubuntu@IP 'cd kaloriya/deploy && sudo docker compose restart app'
# Baza zaxirasi (noutbukka)
ssh -i KEY ubuntu@IP 'cd kaloriya/deploy && sudo docker compose exec -T db pg_dump -U kaloriya kaloriya' > backup.sql
```
