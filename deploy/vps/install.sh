#!/usr/bin/env bash
# DropCatch VPS installer (Ubuntu / Debian). Run from this folder:  sudo ./install.sh
# Installs Docker if needed, asks for your domain, starts DropCatch behind HTTPS, and sets up daily backups.
# Safe to run again: it keeps your .env and data.
set -euo pipefail
cd "$(dirname "$0")"
HERE="$(pwd)"

if [ "$(id -u)" -ne 0 ]; then echo "Please run with sudo: sudo ./install.sh"; exit 1; fi

if ! command -v docker >/dev/null 2>&1; then
  echo "== Installing Docker"
  curl -fsSL https://get.docker.com | sh
fi
docker compose version >/dev/null 2>&1 || { echo "Docker Compose v2 is missing (apt install docker-compose-plugin)"; exit 1; }

if [ ! -f .env ]; then
  DOMAIN="${DOMAIN:-}"; EMAIL="${EMAIL:-}"
  [ -n "$DOMAIN" ] || read -rp "Domain for the console (its DNS A record must point here), e.g. drops.example.com: " DOMAIN
  [ -n "$EMAIL" ] || read -rp "Email for the HTTPS certificate (Let's Encrypt notices): " EMAIL
  [ -n "$DOMAIN" ] && [ -n "$EMAIL" ] || { echo "Domain and email are both needed."; exit 1; }
  cp .env.example .env
  sed -i "s|^DOMAIN=.*|DOMAIN=${DOMAIN}|; s|^EMAIL=.*|EMAIL=${EMAIL}|" .env
  chmod 600 .env
fi
DOMAIN="$(grep -E '^DOMAIN=' .env | cut -d= -f2-)"

# warn (don't stop) if the domain doesn't point at this server yet: the certificate needs it
ME="$(curl -fsS4 https://api.ipify.org 2>/dev/null || true)"
DNS="$(getent ahostsv4 "$DOMAIN" 2>/dev/null | awk 'NR==1{print $1}' || true)"
if [ -n "$ME" ] && [ "$ME" != "$DNS" ]; then
  echo "NOTE: $DOMAIN points to '${DNS:-nothing}', this server is $ME. HTTPS starts working once the DNS A record points here."
fi

mkdir -p data/sales data/backups
chown -R 1000:1000 data

if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow OpenSSH >/dev/null; ufw allow 80/tcp >/dev/null; ufw allow 443 >/dev/null
fi

echo "== Building and starting DropCatch"
docker compose up -d --build

cat > /etc/cron.d/dropcatch-backup <<CRON
# DropCatch: daily database backup into ${HERE}/data/backups, keeping 14
17 3 * * * root cd ${HERE} && docker compose exec -T dropcatch python /app/vps_server.py backup /data/backups --keep 14 >/dev/null 2>&1
CRON

echo "== Waiting for DropCatch to start"
for _ in $(seq 1 60); do
  [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q dropcatch)" 2>/dev/null)" = healthy ] && break
  sleep 2
done

if [ ! -s data/dropcatch.db ] || ! docker compose exec -T dropcatch python -c "import sys; from dropcatch.db import DB; from dropcatch.auth import has_admin; sys.exit(0 if has_admin(DB('/data/dropcatch.db')) else 1)"; then
  echo
  echo "== Create your admin login (you sign in to the console with it)"
  docker compose exec dropcatch python /app/vps_server.py admin
fi
echo
echo "DropCatch is running: https://${DOMAIN}"
echo "Forgot the password? sudo docker compose exec dropcatch python /app/vps_server.py admin"
echo "Data, sales CSVs and backups: ${HERE}/data   |   Update later: sudo ./update.sh"
