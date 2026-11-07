#!/usr/bin/env bash
# Updates the running site: pull code, build, migrate, restart. Run from the API repo on the server.
# Set PANEL_DIR to the zebelladesign-cms checkout to rebuild the admin panel as well.
set -euo pipefail

cd "$(dirname "$0")"
set -a
source ./.env
set +a

git -C .. pull --ff-only
docker compose build api
docker compose up -d db
docker compose run --rm api python manage.py migrate --noinput

if [[ -n "${PANEL_DIR:-}" ]]; then
  git -C "$PANEL_DIR" pull --ff-only
  (cd "$PANEL_DIR" && npm ci && VITE_API_BASE_URL="https://${API_DOMAIN}" npm run build)
  mkdir -p "$ADMIN_DIST"
  cp -r "$PANEL_DIR"/dist/. "$ADMIN_DIST"/
fi

docker compose up -d
docker compose ps
