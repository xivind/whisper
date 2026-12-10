#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

export WHISPER_DB_PATH="${WHISPER_DB_PATH:-./data/whisper.db}"
exec uv run uvicorn whisper.main:app_from_env --factory --reload \
  --host 127.0.0.1 --port 8000
