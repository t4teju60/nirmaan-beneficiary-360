# Nirmaan One — Local Testing Guide

This guide covers running **Nirmaan One** locally to test the three roles (**Admin**, **Project Manager**, **Field Operator**), project scoping, and the merge-request / unmerge workflow.
The default `DATABASE_URL` in `.env.example` is SQLite (`sqlite:///./nirmaan.db`); set `DATABASE_URL` in `.env` (or start `docker compose up -d db`) to use local PostgreSQL.

---

## 1. Setup

### Linux / macOS / WSL (via `Makefile`)
```bash
make install          # venv + backend and frontend dependencies
cp .env.example .env  # optional: edit DATABASE_URL for PostgreSQL
```

### Windows / Manual Setup
```powershell
pip install -e "backend[dev]"
cd frontend && npm install --legacy-peer-deps
cd ..
copy .env.example .env
```

To run against **local PostgreSQL** via Docker:
```bash
docker compose up -d db
```
And in `.env`, set:
```env
DATABASE_URL=postgresql+psycopg://nirmaan:nirmaan@localhost:5432/nirmaan
```

Default seeded users (overridable in `.env`):
- `ADMIN_EMAIL=admin@nirmaan.local` / `ADMIN_PASSWORD=admin123`
- `PM_EMAIL=pm@nirmaan.local` / `PM_PASSWORD=pm123`
- `FIELD_EMAIL=field@nirmaan.local` / `FIELD_PASSWORD=field123`

---

## 2. Seed the Database

### With `make`
```bash
make seed        # synthetic demo data + `make seed-local`
make seed-local  # role data only: 3 users, 3 sample projects, assignments, beneficiaries,
                 # milestones, identity_links, and 1 pending merge request (idempotent)
```

### Without `make` (Windows / direct CLI)
```bash
cd backend
python -m app.cli seed-local
```

---

## 3. Start the App

### With `make`
```bash
make dev   # FastAPI on http://127.0.0.1:8000, Vite on http://127.0.0.1:5173
```

### Without `make` (two terminals)
```bash
# Terminal 1 (Backend)
cd backend && python -m uvicorn app.main:app --reload --port 8000

# Terminal 2 (Frontend)
cd frontend && npm run dev
```

---

## 4. Seeded Test Accounts & Routes

| Role | Email | Password | Landing Route | Extra Role Routes |
|---|---|---|---|---|
| **Admin** | `admin@nirmaan.local` | `admin123` | `/dashboard/admin` (Overview) | `/admin` (Admin console), `/users`, `/projects`, `/merge-requests`, `/audit`, `/dashboard/pm`, `/dashboard/field` |
| **Project Manager** | `pm@nirmaan.local` | `pm123` | `/dashboard/pm` | `/projects`, `/merge-requests`, `/beneficiaries`, `/review`, `/suggestions`, `/ingest`, `/ocr` |
| **Field Operator** | `field@nirmaan.local` | `field123` | `/dashboard/field` | `/beneficiaries` (assigned projects only) |

Open **http://127.0.0.1:5173/login** in your browser.

---

## 5. Verification Checklist

1. **Login as each of the 3 test users**:
   - Admin lands on `/dashboard/admin` (Overview) and can open `/admin` (Admin console).
   - Project Manager lands on `/dashboard/pm`.
   - Field Operator lands on `/dashboard/field`.
2. **RBAC enforcement**:
   - Field Operator attempting to create a project (`POST /api/projects`), approve/reject merges, unmerge, or access `/dashboard/admin`, `/admin`, or `/dashboard/pm` receives `403 Forbidden` (API) / Access Denied (UI).
   - Project Manager sees only managed projects (`Bengaluru North School Cohort 2025`, `Mysuru Retail Skilling Batch 1`) and cannot see Admin-only projects (`Bengaluru Impact Hiring Drive`) or `/users` / `/audit`.
   - Admin has full access to all projects, user/role management (`/users`), merge approvals (`/merge-requests`), unmerge, and `app_logs` (`/audit`).
3. **Direct entry (`DIRECT` portal) & Project entry**:
   - `+ Add person` and `Bulk upload` are available on the Overview, PM dashboard, and Beneficiaries page.
   - Admin/PM can enter someone in `Not in a program yet` (`DIRECT` portal) without creating an enrollment; Field Operators must pick an assigned project.
4. **Merging & Unmerging Flow**:
   - Field Operator enters a beneficiary matching an existing person on `phone + dob` or `name + dob + centre` -> system creates a `pending` `merge_requests` row without auto-merging.
   - Project Manager accepts -> both `identity_links` point to one `canonical_beneficiary_id`, enrollments/milestones move to canonical profile, funnel count does not double-count, and `app_logs` records the merge.
   - Project Manager rejects -> pair is marked `rejected` and not suggested again unless beneficiary data changes.
   - Admin clicks **Unmerge (Admin)** -> removes one `identity_links` row and restores separate active profiles without deleting any data.
5. **Automated Tests**:
   ```bash
   cd backend && python -m pytest -q
   cd frontend && npm test
   ```
