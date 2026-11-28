#!/usr/bin/env bash
# Noutbukdan serverga joylash (va keyingi yangilanishlar ham shu buyruq bilan):
#   ./deploy/deploy.sh ubuntu@SERVER_IP https://kaloriya-ai.vercel.app
# Oracle bergan SSH kalit:  SSH_KEY=~/Downloads/ssh-key.key ./deploy/deploy.sh ...
set -euo pipefail

SERVER="${1:?Foydalanish: ./deploy/deploy.sh ubuntu@SERVER_IP [https://MINIAPP.vercel.app]}"
WEBAPP="${2:-}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_OUT="$ROOT/deploy/.env"
REMOTE_DIR="kaloriya"
SSH_OPTS=(-o StrictHostKeyChecking=accept-new)
[ -n "${SSH_KEY:-}" ] && SSH_OPTS+=(-i "$SSH_KEY")

ip="${SERVER#*@}"

get() { grep -E "^$1=" "$ROOT/.env" 2>/dev/null | tail -1 | cut -d= -f2- || true; }

# --- deploy/.env: lokal .env dagi kalitlar + server sozlamalari ---
if [ ! -f "$ENV_OUT" ]; then
  echo "==> deploy/.env yaratilmoqda"
  {
    echo "DOMAIN=${ip//./-}.sslip.io"
    echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
    echo "WEBAPP_URL=$WEBAPP"
    echo "CORS_ORIGINS=$WEBAPP"
    for k in BOT_TOKEN GEMINI_API_KEY GEMINI_MODEL GROQ_API_KEY GROQ_MODEL OPENROUTER_API_KEY OPENROUTER_MODEL \
             AI_PROVIDER_ORDER AI_TIMEOUT_SECONDS DAILY_AI_LIMIT PEXELS_API_KEY; do
      echo "$k=$(get "$k")"
    done
  } > "$ENV_OUT"
  chmod 600 "$ENV_OUT"
elif [ -n "$WEBAPP" ]; then
  # Mini App manzili o'zgargan bo'lsa yangilaymiz
  sed -i.bak -e "s|^WEBAPP_URL=.*|WEBAPP_URL=$WEBAPP|" -e "s|^CORS_ORIGINS=.*|CORS_ORIGINS=$WEBAPP|" "$ENV_OUT"
  rm -f "$ENV_OUT.bak"
fi
DOMAIN="$(grep -E '^DOMAIN=' "$ENV_OUT" | cut -d= -f2-)"

echo "==> Fayllar serverga yuborilmoqda ($SERVER)"
ssh "${SSH_OPTS[@]}" "$SERVER" "mkdir -p $REMOTE_DIR"
rsync -az --delete -e "ssh ${SSH_OPTS[*]}" \
  --exclude .venv --exclude __pycache__ --exclude '*.pyc' --exclude .pytest_cache \
  --exclude '*.db' --exclude media --exclude samples \
  "$ROOT/backend" "$ROOT/deploy" "$SERVER:$REMOTE_DIR/"

echo "==> Serverda ishga tushirilmoqda"
ssh "${SSH_OPTS[@]}" "$SERVER" "bash $REMOTE_DIR/deploy/server-setup.sh && cd $REMOTE_DIR/deploy && sudo docker compose up -d --build --remove-orphans && sudo docker image prune -f >/dev/null"

echo "==> Tekshirilmoqda: https://$DOMAIN/api/health"
for i in $(seq 1 30); do
  if curl -fsS "https://$DOMAIN/api/health" >/dev/null 2>&1; then
    echo "✅ Tayyor! Backend: https://$DOMAIN"
    echo "   Vercel'da VITE_API_URL=https://$DOMAIN bo'lishi kerak."
    exit 0
  fi
  sleep 5
done
echo "⚠️  Backend javob bermadi. Loglar: ssh $SERVER 'cd $REMOTE_DIR/deploy && sudo docker compose logs --tail=80 app caddy'"
exit 1
