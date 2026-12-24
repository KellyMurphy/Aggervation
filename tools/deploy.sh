#!/usr/bin/env bash
# Update the live site: rebuild and restart the Docker container, wait until the new version answers,
# then clear Cloudflare's cache for the game's address (only that address, not the rest of the domain).
#
#   tools/deploy.sh                 update the site, then clear the cache
#   tools/deploy.sh --purge-only    just clear the cache
#
# Needs these in .env (see "Updating the live site" in the README):
#   CLOUDFLARE_API_TOKEN   a token with only the Cache Purge permission
#   CLOUDFLARE_ZONE_ID     the domain's zone ID
#   CLOUDFLARE_HOSTNAME    the game's address, such as game.example.com
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "deploy: $*" >&2; exit 1; }

# A setting from the environment, or else from .env. Read, not sourced: .env isn't a shell script.
setting() {
  local value="${!1:-}"
  if [[ -z "$value" && -f .env ]]; then
    value=$(sed -n "s/^$1=//p" .env | tail -n 1 | tr -d "\"'\r")
  fi
  printf '%s' "$value"
}

purge_only=false
case "${1:-}" in
  "") ;;
  --purge-only) purge_only=true ;;
  *) fail "unknown option: $1 (the only one is --purge-only)" ;;
esac

token=$(setting CLOUDFLARE_API_TOKEN)
zone=$(setting CLOUDFLARE_ZONE_ID)
host=$(setting CLOUDFLARE_HOSTNAME)
# Checked first, so the site is never updated with no way to clear the cache.
[[ -n "$token" && -n "$zone" && -n "$host" ]] ||
  fail "set CLOUDFLARE_API_TOKEN, CLOUDFLARE_ZONE_ID and CLOUDFLARE_HOSTNAME in .env first. Nothing was changed."

if ! $purge_only; then
  docker compose up --build -d
  # Clear the cache only once the new server answers, or Cloudflare could pick up an error page.
  port=$(setting AGGRAVATION_PORT)
  url="http://127.0.0.1:${port:-8500}/api/version"
  echo "Waiting for the new version to start..."
  for ((i = 0; ; i++)); do
    curl -fs -m 2 -o /dev/null "$url" && break
    ((i < 60)) || fail "the site didn't answer within a minute or so, so the cache wasn't cleared. See: docker compose logs"
    sleep 1
  done
fi

# The token goes in on stdin, so it doesn't show in the list of running programs.
answer=$(curl -sS -m 30 --config - \
  --json "{\"hosts\":[\"$host\"]}" \
  "https://api.cloudflare.com/client/v4/zones/$zone/purge_cache" \
  <<<"header = \"Authorization: Bearer $token\"") ||
  fail "couldn't reach Cloudflare. The cache wasn't cleared; try again with: tools/deploy.sh --purge-only"
grep -Eq '"success": *true' <<<"$answer" ||
  fail "Cloudflare refused to clear the cache: $answer
Fix that, then run: tools/deploy.sh --purge-only"
echo "Cloudflare's cache is cleared for $host."
