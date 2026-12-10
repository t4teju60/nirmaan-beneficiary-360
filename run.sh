#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

# ---- Resolve working Python 3.11+ interpreter (skips Windows Store python3.exe stub) ----
PY=""
pick_python() {
  local cand="$1"
  if [[ -n "$cand" ]] && "$cand" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >/dev/null 2>&1; then
    PY="$cand"
    return 0
  fi
  return 1
}

for candidate in \
  "$ROOT_DIR/.venv/bin/python" \
  "$ROOT_DIR/.venv/Scripts/python.exe" \
  "$(command -v python 2>/dev/null || true)" \
  "$(command -v python3 2>/dev/null || true)" \
  "/c/Python313/python.exe" \
  "/c/Python312/python.exe" \
  "/c/Python311/python.exe"; do
  if pick_python "$candidate"; then
    break
  fi
done

if [[ -z "$PY" ]]; then
  echo "Error: Python 3.11+ is required but no working interpreter was found." >&2
  exit 1
fi
echo "Using Python: $PY"

if ! command -v npm >/dev/null 2>&1; then
  echo "Error: Node.js / npm is required but was not found on PATH." >&2
  exit 1
fi

# ---- Install backend / frontend dependencies if missing ----
if ! "$PY" -c "import fastapi, uvicorn, sqlalchemy, alembic" >/dev/null 2>&1; then
  echo "Installing backend dependencies..."
  "$PY" -m pip install -e "$ROOT_DIR/backend[dev]"
fi

if [[ ! -d "$ROOT_DIR/frontend/node_modules" ]]; then
  echo "Installing frontend dependencies..."
  (cd "$ROOT_DIR/frontend" && npm install --legacy-peer-deps --no-audit --no-fund)
fi

# ---- Database selection (respect env/.env, fall back to SQLite if Postgres is unreachable) ----
if [[ "${1:-}" == "--sqlite" ]]; then
  export DATABASE_URL="sqlite:///./nirmaan.db"
fi

if [[ -z "${DATABASE_URL:-}" && -f "$ROOT_DIR/.env" ]]; then
  ENV_DB_URL="$(grep -E '^DATABASE_URL=' "$ROOT_DIR/.env" | tail -n 1 | cut -d '=' -f 2- | tr -d "\r\"'" || true)"
  if [[ -n "$ENV_DB_URL" ]]; then
    export DATABASE_URL="$ENV_DB_URL"
  fi
fi

if [[ "${DATABASE_URL:-}" == postgresql* ]]; then
  if ! (cd "$ROOT_DIR/backend" && "$PY" -c "from app.db import engine; engine.connect().close()" >/dev/null 2>&1); then
    echo "PostgreSQL in DATABASE_URL is not reachable; falling back to SQLite (backend/nirmaan.db)."
    export DATABASE_URL="sqlite:///./nirmaan.db"
  fi
fi

export DATABASE_URL="${DATABASE_URL:-sqlite:///./nirmaan.db}"
echo "Using database: $DATABASE_URL"

# ---- Run Alembic migrations and idempotent reference seeding ----
echo "Running database migrations and seeding reference data..."
(
  cd "$ROOT_DIR/backend"
  "$PY" -m app.cli migrate
  "$PY" -m app.cli seed-reference
)

# ---- Start backend and frontend together with clean shutdown ----
BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  echo ""
  echo "Shutting down Nirmaan One..."
  if [[ -n "$FRONTEND_PID" ]] && kill -0 "$FRONTEND_PID" >/dev/null 2>&1; then
    kill "$FRONTEND_PID" >/dev/null 2>&1 || true
  fi
  if [[ -n "$BACKEND_PID" ]] && kill -0 "$BACKEND_PID" >/dev/null 2>&1; then
    kill "$BACKEND_PID" >/dev/null 2>&1 || true
  fi
  wait >/dev/null 2>&1 || true
}

trap cleanup INT TERM EXIT

echo "Starting FastAPI backend on http://127.0.0.1:8000 ..."
(
  cd "$ROOT_DIR/backend"
  exec "$PY" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
) &
BACKEND_PID=$!

echo "Starting Vite frontend on http://127.0.0.1:5173 ..."
(
  cd "$ROOT_DIR/frontend"
  exec npm run dev -- --host 127.0.0.1 --port 5173
) &
FRONTEND_PID=$!

echo ""
echo "Nirmaan One is starting!"
echo "  Frontend: http://127.0.0.1:5173"
echo "  API Docs: http://127.0.0.1:8000/docs"
echo "  Geography: http://127.0.0.1:5173/geography"
echo "  Dev logins: admin@nirmaan.local / admin123 | pm@nirmaan.local / pm123 | field@nirmaan.local / field123"
echo "Press Ctrl+C to stop both servers."
echo ""

wait
