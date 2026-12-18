#!/usr/bin/env bash
# Update DropCatch on the VPS to the latest version on GitHub, keeping your data. Run: sudo ./update.sh
set -euo pipefail
cd "$(dirname "$0")"
docker compose exec -T dropcatch python /app/vps_server.py backup /data/backups --keep 14 || true
git -C ../.. pull --ff-only
docker compose up -d --build
docker image prune -f >/dev/null
echo "Updated. Running version: $(docker compose exec -T dropcatch dropcatch --version)"
