#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

: "${WHISPER_BIND:?Set WHISPER_BIND in .env to the LAN address, e.g. 192.168.1.10}"
if [[ "$WHISPER_BIND" == "0.0.0.0" || "$WHISPER_BIND" == "::" ]]; then
  echo "WHISPER_BIND must be the host's LAN address, not ${WHISPER_BIND}." >&2
  exit 1
fi
HOST_PORT="${HOST_PORT:-8007}"

docker rm -f whisper >/dev/null 2>&1 || true
docker rmi whisper:latest >/dev/null 2>&1 || true

docker build --build-arg "WHISPER_COMMIT=$(git rev-parse --short HEAD)" \
  -t whisper:latest .

docker run -d --name whisper --restart unless-stopped \
  -p "${WHISPER_BIND}:${HOST_PORT}:8000" \
  -v whisper-data:/data \
  -e WHISPER_DB_PATH=/data/whisper.db \
  -e TZ="${TZ:-UTC}" \
  whisper:latest
