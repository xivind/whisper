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
case "$WHISPER_BIND" in
  0.0.0.0 | 0 | :: | "[::]" | "*")
    echo "WHISPER_BIND must be the host's LAN address, not ${WHISPER_BIND}." >&2
    exit 1
    ;;
esac
HOST_PORT="${HOST_PORT:-8007}"
# The names a browser or agent may use to reach Whisper: the bind address plus any names in
# WHISPER_ALLOWED_HOSTS (comma-separated). Anything else is refused, which stops DNS rebinding.
ALLOWED_HOSTS="${WHISPER_BIND}${WHISPER_ALLOWED_HOSTS:+,${WHISPER_ALLOWED_HOSTS}}"

# Build first, so a failed build leaves the running container alone.
old_image="$(docker image inspect --format '{{.Id}}' whisper:latest 2>/dev/null || true)"
docker build --build-arg "WHISPER_COMMIT=$(git rev-parse --short HEAD)" \
  -t whisper:latest .

docker rm -f whisper >/dev/null 2>&1 || true
docker run -d --name whisper --restart unless-stopped \
  -p "${WHISPER_BIND}:${HOST_PORT}:8000" \
  -v whisper-data:/data \
  -e WHISPER_DB_PATH=/data/whisper.db \
  -e WHISPER_ALLOWED_HOSTS="${ALLOWED_HOSTS}" \
  -e TZ="${TZ:-UTC}" \
  whisper:latest

new_image="$(docker image inspect --format '{{.Id}}' whisper:latest)"
if [[ -n "$old_image" && "$old_image" != "$new_image" ]]; then
  docker rmi "$old_image" >/dev/null 2>&1 || true
fi
