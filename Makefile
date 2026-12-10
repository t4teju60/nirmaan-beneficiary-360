# Nirmaan One developer commands. Uses a local venv (.venv) and SQLite by default;
# set DATABASE_URL (see .env.example) to use PostgreSQL, or run `docker-compose up`.
SHELL := /bin/bash
PY := $(CURDIR)/.venv/bin/python
SEED ?= 42
N ?= 3000
# The synthetic data describes the world on this date; ages and eligibility are computed against it.
# Override with AS_OF_DATE= (empty) to use today, or set it in .env.
AS_OF_DATE ?= 2025-06-30
export AS_OF_DATE

.PHONY: install dev backend frontend migrate seed datagen fixtures scans test test-backend test-frontend test-quality eval ocr-eval demo-pointers demo-kit seed-local clean

install:
	@test -x $(PY) || uv venv --python 3.11 .venv || python3 -m venv .venv
	@if command -v uv >/dev/null; then VIRTUAL_ENV=.venv uv pip install -q -e "backend[dev]"; else $(PY) -m pip install -q -e "backend[dev]"; fi
	cd frontend && npm install --legacy-peer-deps --no-audit --no-fund

migrate:
	cd backend && $(PY) -m app.cli migrate && $(PY) -m app.cli seed-reference

datagen:
	$(PY) -m datagen.generate --seed $(SEED) --n $(N) --out datagen/out
	$(PY) -m datagen.scans --seed $(SEED) --out datagen/out

fixtures:
	$(PY) -m datagen.generate --seed $(SEED) --n 200 --out datagen/fixture

# Fresh demo database: generate synthetic data + scans, migrate, seed reference data, load the portal files.
# Two files (school_portal_2024.csv, skills_portal_batchB.csv) are held back for the live demo upload (docs/DEMO.md).
seed: datagen
	rm -f backend/nirmaan.db backend/nirmaan.db-wal backend/nirmaan.db-shm
	$(MAKE) migrate
	cd backend && $(PY) -m app.cli load-demo --dir ../datagen/out && $(PY) -m app.cli refresh-suggestions
	$(MAKE) seed-local

# Role testing data: Admin / Project Manager / Field Operator users, sample projects and assignments (idempotent)
seed-local:
	cd backend && $(PY) -m app.cli seed-local

backend:
	cd backend && $(PY) -m uvicorn app.main:app --reload --port 8000

frontend:
	cd frontend && npm run dev

dev: migrate
	@trap 'kill 0' EXIT; \
	(cd backend && $(PY) -m uvicorn app.main:app --reload --port 8000) & \
	(cd frontend && npm run dev) & \
	wait

test: test-backend test-frontend

test-backend:
	cd backend && $(PY) -m pytest -q

test-frontend:
	cd frontend && npx vitest run

# Matching / suggestion quality gate (section 12.8): fails if targets regress
test-quality:
	$(PY) -m datagen.evaluate --data datagen/out --report docs/MATCHING_REPORT.md --gate

eval:
	$(PY) -m datagen.evaluate --data datagen/out --report docs/MATCHING_REPORT.md

# Field-level accuracy of real Tesseract on the synthetic scans (report only)
ocr-eval:
	$(PY) -m datagen.ocr_eval --report docs/OCR_REPORT.md

# Concrete records to open for each step of docs/DEMO.md
demo-pointers:
	$(PY) -m datagen.demo_pointers

# Verified demo files in demo/ (new registrations to dedupe, a scan to OCR); run after `make seed`
demo-kit:
	$(PY) -m datagen.demo_kit

clean:
	rm -rf backend/nirmaan.db* backend/storage frontend/dist
