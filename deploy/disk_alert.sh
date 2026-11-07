#!/usr/bin/env bash
# Run from cron. Posts to ALERT_WEBHOOK_URL when disk use passes the threshold (80% by default).
set -euo pipefail

cd "$(dirname "$0")"
set -a
source ./.env
set +a

THRESHOLD="${DISK_ALERT_THRESHOLD:-80}"
USED="$(df --output=pcent / | tail -1 | tr -dc '0-9')"

if (( USED >= THRESHOLD )); then
  echo "Disk is ${USED}% full (threshold ${THRESHOLD}%)"
  if [[ -n "${ALERT_WEBHOOK_URL:-}" ]]; then
    curl -s -m 15 -X POST -H 'Content-Type: application/json' \
      -d "{\"text\": \"Zebella server $(hostname): disk is ${USED}% full\"}" "$ALERT_WEBHOOK_URL"
  fi
fi
