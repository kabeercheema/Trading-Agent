#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is required. Install and start Docker, then run this launcher again." >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker is installed but its engine is not running. Start Docker, then try again." >&2
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose v2 is required. Update Docker, then try again." >&2
  exit 1
fi

echo "Starting Northstar TSX Advisor..."
docker compose up -d --build

attempt=0
until curl --fail --silent http://127.0.0.1:8787/api/v1/health >/dev/null 2>&1; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 60 ]; then
    docker compose logs --tail 80 app
    echo "Northstar did not become healthy." >&2
    exit 1
  fi
  sleep 2
done

echo "Northstar is ready at http://127.0.0.1:8787"
if command -v open >/dev/null 2>&1; then open http://127.0.0.1:8787
elif command -v xdg-open >/dev/null 2>&1; then xdg-open http://127.0.0.1:8787
fi
