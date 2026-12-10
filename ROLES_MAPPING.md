# Roles, Terminology, and Schema Mapping (`ROLES_MAPPING.md`)

This document records how the existing **Nirmaan One** repository (with `README.md` as the source of truth) maps to the 3-role RBAC, project hierarchy, database schema, and local testing requirements.

---

## 1. Repository & Stack Conflicts Resolved

| Topic | Prompt Assumption | Existing Repository (`README.md`) | Resolution Used |
|---|---|---|---|
| **Backend & `package.json`** | Single `package.json` and `src/` folder | Python 3.11+ FastAPI (`backend/app/`) + React/Vite (`frontend/src/`), `frontend/package.json`, `backend/pyproject.toml`, `Makefile` | Kept the existing folder structure. Role seeding is `make seed-local` (`python -m app.cli seed-local`); no root `package.json`. |
| **JWT Secret env var** | `JWT_SECRET` | `SECRET_KEY` in `backend/app/config.py` and `.env.example` | Kept `SECRET_KEY`. |
| **Database engine** | Local Postgres via `DATABASE_URL` in `.env` | `.env.example` defaults to SQLite with a commented PostgreSQL URL | Unchanged: SQLite by default, PostgreSQL by setting `DATABASE_URL`. |

---

## 2. Terminology Mapping (`README.md` -> Implementation)

| Term | Definition in `README.md` / Codebase | Mapping & Implementation |
|---|---|---|
| **Program** | Nirmaan's 3 lifecycle stages: School Adoption (`SA`), Skill Development (`SD`), Impact Hiring (`IH`), each linked to a Portal (`SCHOOL`, `SKILLS`, `HIRING`). A 4th `DIRECT` portal ("Direct entry") supports adding people who are not yet enrolled in any program. | Preserved `program` (`SA`, `SD`, `IH`) as the top-level lifecycle stages and `DIRECT` for un-enrolled identity entry. Exposed a compatibility SQL view `programs` pointing to `program`. |
| **Project** | `README.md` does not define a separate `projects` entity; `enrollment.project_name` previously held an optional string (academic year / batch / school). | Added a first-class `projects` table (`id, program_id, name, centre, cohort, status, created_by, created_at`) linked to `program`, plus `project_assignments` linking users (`project_manager`, `field_operator`) to projects. `enrollment.project_id` links enrollments to `projects`, while preserving `enrollment.project_name` for backward compatibility with existing spreadsheet/OCR imports. |
| **Beneficiary** | Canonical master person (`NOP-xxxxxx` `nirmaan_id`) in `beneficiary`, reconstructed from portal `source_record`s without a single shared ID. | Preserved `beneficiary` as the canonical profile table (adding `created_by`), plus compatibility view `beneficiaries`. Merged duplicates set `status = 'merged'` and `merged_into_id = canonical_id` so data is never deleted and funnel counts never double-count. |
| **Enrollment & Milestone** | `enrollment` links a beneficiary to a `program` (with `status`, `start_date`, `exit_date`, `outcome`, `program_data`); `event` stores derived and manual lifecycle timeline events. | Extended `enrollment` with `project_id`, `end_date` (synced with `exit_date`), `source_db`, `source_id`, `created_at` (plus compatibility view `enrollments`). Added `milestones` (`id, enrollment_id, event_type, event_date, notes, created_at`) alongside `event`. |
| **Identity Links & Merge Requests** | `source_record`, `identifier`, `match_candidate`, and `merge_log`. | Added `identity_links` (PK `source_db, source_id` -> `canonical_beneficiary_id`) and `merge_requests` (`primary_beneficiary_id`, `duplicate_beneficiary_id`, `match_score`, `reason`, `status` in `pending|approved|rejected`, `requested_by`, `reviewed_by`, timestamps) while preserving `source_record`, `match_candidate`, and `merge_log` so existing batch ingestion and tests remain intact. |
| **Logs** | `audit_log` (`user_id, action, entity_type, entity_id, detail, ts`). | Added `app_logs` (`id, actor, action, table_name, record_id, old_value JSONB, new_value JSONB, created_at`) alongside `audit_log` so both existing audit trails and new merge/entity change logs are recorded. |

---

## 3. Roles & Permissions Mapping

`README.md` only provisioned a single `admin` user (`admin@nirmaan.local` / `admin123`), while `plan.md` and `docs/DECISIONS.md` noted `require_role(...)` was designed as the extension point for additional roles.

| Prompt Role | DB Canonical `app_user.role` | Display Label | Seeded Test Account | Responsibilities & Access Boundaries |
|---|---|---|---|---|
| **Admin** | `admin` | `Admin` | `admin@nirmaan.local` | Complete system access: manage users & roles (`/api/users`), manage programs/portals/rules/matching settings, create/manage all projects & assignments, view/edit all beneficiaries across all projects, review & approve/reject merge requests, **unmerge** (`Admin` only), unlink source records, run campaigns & OCR/spreadsheet ingestion, view `app_logs` and `audit_log`, land on `/dashboard/admin` (Overview) and access `/admin` (Admin console), `/dashboard/pm`, and `/dashboard/field`. |
| **Project Manager** | `project_manager` | `Project Manager` | `pm@nirmaan.local` | Create and manage projects and cohorts (`POST/PATCH /api/projects`), assign Field Operators to projects they manage (`POST/DELETE /api/projects/{id}/assignments`), view & edit beneficiaries in managed projects only (`403` on unmanaged projects/beneficiaries), review merge requests & review queue for managed projects and accept/reject merges (`403` on unmerge), monitor per-project funnel, dropout alerts, and next-stage eligibility alerts, view `/dashboard/pm` (`403` on `/dashboard/admin`, `/admin`, `/dashboard/field`, `/api/users`, `/api/settings/*`, `/api/audit-log`, `/api/app-logs`). |
| **Field Operator** | `field_operator` | `Field Operator` | `field@nirmaan.local` | Enter individual beneficiary details for **assigned projects only** (`POST /api/projects/{id}/beneficiaries`, `POST /api/beneficiaries`, or `+ Add person` with an assigned `project_id`), view & edit only beneficiaries in assigned projects (`403` on unassigned projects/beneficiaries), search beneficiaries in assigned projects only, view `/dashboard/field` (`403` on `/dashboard/admin`, `/admin`, `/dashboard/pm`, `POST /api/projects`, merge/unmerge endpoints, review queue, user management, settings, audit logs). |

> **Compatibility note:** Existing `backend/tests/test_auth.py` asserts `role == "admin"` for `admin@nirmaan.local`. Using lowercase canonical role identifiers (`admin`, `project_manager`, `field_operator`) preserves backwards compatibility while API responses also expose `role_label` (`Admin`, `Project Manager`, `Field Operator`) and backend helpers accept both forms when validating input.

