#!/bin/sh
set -e
PORT="${PORT:-8000}"
python -m app.cli migrate
python -m app.cli seed-reference
if [ "${SEED_DEMO:-0}" = "1" ]; then
  ./deploy/seed_demo.sh
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --proxy-headers --forwarded-allow-ips='*'
