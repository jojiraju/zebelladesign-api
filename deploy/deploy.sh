#!/usr/bin/env bash
# Updates the running site: pull code, build, migrate, restart. Run from the API repo on the server.
# PANEL_DIR and WEB_DIR (set in .env) point at the zebelladesign-cms and zebelladesign-web checkouts.
set -euo pipefail

cd "$(dirname "$0")"
set -a
source ./.env
set +a

PANEL_DIR="${PANEL_DIR:-/srv/zebella/panel}"
WEB_DIR="${WEB_DIR:-/srv/zebella/web}"
ADMIN_DIST="${ADMIN_DIST:-/srv/zebella/admin}"

if [[ ! -f web_auth.caddy ]]; then
  echo "No website password yet. Run ./set_site_password.sh first" >&2
  echo "(or create an empty web_auth.caddy to open the website to everyone)." >&2
  exit 1
fi

for dir in "$PANEL_DIR" "$WEB_DIR"; do
  [[ -d "$dir/.git" ]] || { echo "Missing checkout: $dir" >&2; exit 1; }
done

echo "== Pulling code"
git -C .. pull --ff-only
git -C "$PANEL_DIR" pull --ff-only
git -C "$WEB_DIR" pull --ff-only

echo "== Building the admin panel"
# Built inside a Node container so the server itself doesn't need Node.js.
docker run --rm -v "$PANEL_DIR":/app -w /app -e VITE_API_BASE_URL="https://${API_DOMAIN}" node:22-alpine \
  sh -c "npm ci --no-audit --no-fund && npm run build"
mkdir -p "$ADMIN_DIST"
rm -rf "${ADMIN_DIST:?}"/*
cp -r "$PANEL_DIR"/dist/. "$ADMIN_DIST"/

echo "== Building the backend and website"
docker compose build api web
docker compose up -d db
docker compose run --rm api python manage.py migrate --noinput

echo "== Starting everything"
docker compose up -d
docker compose ps
