#!/bin/sh
# Load the synthetic demo dataset (same as `make seed`) if the database has no beneficiaries yet.
set -e
cd /app/backend
if ! python -c "
import sys
from sqlalchemy import func, select
from app.db import SessionLocal
from app.models import Beneficiary
db = SessionLocal()
sys.exit(0 if (db.scalar(select(func.count()).select_from(Beneficiary)) or 0) == 0 else 1)
"; then
  echo "SEED_DEMO: database already has beneficiaries, skipping"
  exit 0
fi
echo "SEED_DEMO: generating synthetic data"
OUT=/tmp/demo-out
cd /app && python -m datagen.generate --seed "${SEED:-42}" --n "${N:-3000}" --out "$OUT"
cd /app/backend
python -m app.cli load-demo --dir "$OUT"
python -m app.cli refresh-suggestions
python -m app.cli seed-local
echo "SEED_DEMO: done"
