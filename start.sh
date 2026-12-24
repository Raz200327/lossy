#!/bin/sh
# Run ./start.sh for local use, or ./start.sh --tunnel https://runs.example.com
set -eu
cd "$(dirname "$0")"
if ! docker compose version >/dev/null 2>&1; then
  echo "Install Docker with Compose v2 before starting lossy." >&2
  exit 1
fi
if [ ! -f .env ] || [ "$#" -gt 0 ]; then
  python3 scripts/setup.py "$@"
fi
docker compose config --quiet
docker compose up -d --build --wait --remove-orphans
docker compose ps
echo "Use the PUBLIC_URL in .env and register with its SIGNUP_CODE. Keep .env private."
