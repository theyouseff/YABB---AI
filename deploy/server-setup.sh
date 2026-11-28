#!/usr/bin/env bash
# Serverda BIR MARTA ishga tushiriladi (deploy.sh o'zi chaqiradi): Docker, firewall, swap.
# Oracle Cloud Ubuntu 22.04/24.04 (AMD yoki Ampere ARM) uchun tekshirilgan.
set -euo pipefail

if ! command -v docker >/dev/null 2>&1; then
  echo "==> Docker o'rnatilmoqda"
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi

echo "==> 80 va 443 portlar ochilmoqda (Oracle Ubuntu'da iptables sukut bo'yicha yopiq)"
for port in 80 443; do
  if ! sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null; then
    sudo iptables -I INPUT 5 -p tcp --dport "$port" -m state --state NEW -j ACCEPT
  fi
done
if ! dpkg -s iptables-persistent >/dev/null 2>&1; then
  echo iptables-persistent iptables-persistent/autosave_v4 boolean true | sudo debconf-set-selections
  echo iptables-persistent iptables-persistent/autosave_v6 boolean true | sudo debconf-set-selections
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent >/dev/null
fi
sudo netfilter-persistent save >/dev/null

# 1 GB RAM'li bepul serverda Docker build uchun swap kerak
if [ "$(swapon --show | wc -l)" -eq 0 ]; then
  echo "==> 2 GB swap yaratilmoqda"
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> Server tayyor"
