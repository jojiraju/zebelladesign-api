#!/usr/bin/env bash
# Nightly backup of the database and uploaded files, sent off this server and kept for 14 days.
# BACKUP_REMOTE is any rclone destination, such as b2:zebella-backups.
set -Eeuo pipefail

cd "$(dirname "$0")"
set -a
source ./.env
set +a

WORK_DIR="${BACKUP_WORK_DIR:-$PWD/backups}"
RCLONE_CONFIG_DIR="${RCLONE_CONFIG_DIR:-$HOME/.config/rclone}"
STAMP="$(date +%Y-%m-%d-%H%M)"
COMPOSE=(docker compose -f docker-compose.yml)

alert() {
  if [[ -n "${ALERT_WEBHOOK_URL:-}" ]]; then
    curl -s -m 15 -X POST -H 'Content-Type: application/json' -d "{\"text\": \"$1\"}" "$ALERT_WEBHOOK_URL" || true
  fi
}
trap 'alert "Zebella backup FAILED on $(hostname)"' ERR

if [[ -z "${BACKUP_REMOTE:-}" ]]; then
  echo "BACKUP_REMOTE is not set, so nothing would leave this server." >&2
  false
fi

mkdir -p "$WORK_DIR"
chmod 700 "$WORK_DIR"
"${COMPOSE[@]}" exec -T db pg_dump -U zebella -Fc zebella > "$WORK_DIR/db-$STAMP.dump"
"${COMPOSE[@]}" exec -T api tar -C /app/media -czf - . > "$WORK_DIR/media-$STAMP.tar.gz"

# rclone runs from its image, so there is nothing extra to install on the server.
rclone() {
  docker run --rm -v "$WORK_DIR:/data" -v "$RCLONE_CONFIG_DIR:/config/rclone" rclone/rclone:1 "$@"
}
rclone copy /data "$BACKUP_REMOTE" --include "*-$STAMP.*"
rclone delete "$BACKUP_REMOTE" --min-age 14d
find "$WORK_DIR" -type f -mtime +2 -delete

echo "Backup $STAMP sent to $BACKUP_REMOTE"
