#!/usr/bin/env bash
# Puts a password on the customer website while it is a demo. Usage: ./set_site_password.sh [username]
# To open the site to everyone later: ./set_site_password.sh --open
set -euo pipefail
cd "$(dirname "$0")"

if [[ "${1:-}" == "--open" ]]; then
  : > web_auth.caddy
  echo "Website password removed. Apply it with: docker compose restart caddy"
  exit 0
fi

user="${1:-zebella}"
read -rsp "New website password: " pw; echo
read -rsp "Type it again: " pw2; echo
[[ "$pw" == "$pw2" ]] || { echo "The passwords don't match." >&2; exit 1; }
[[ ${#pw} -ge 8 ]] || { echo "Use at least 8 characters." >&2; exit 1; }

hash=$(docker run --rm caddy:2-alpine caddy hash-password --plaintext "$pw")
umask 077
cat > web_auth.caddy <<CADDY
basic_auth {
	$user $hash
}
header X-Robots-Tag "noindex, nofollow"
CADDY
echo "Website password set for user '$user'. Apply it with: docker compose restart caddy"
