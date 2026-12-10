# Merging & Deduplication Audit (`MERGE_AUDIT.md`)

## 1. Existing Merging & Deduplication Locations Found

1. **Ingestion Idempotency (`backend/app/ingest/pipeline.py` -> `stage_rows`)**
   - Deduplicates incoming rows only on exact `(portal_id, portal_record_id, content_hash)` in `source_record`.
2. **Batch Matching & Auto-Linking (`backend/app/matching/engine.py` -> `process_batch`, `candidates_for`, `preview_matches`, `resolve_candidate`)**
   - Stores blocking keys in `record_block_key` (`backend/app/matching/blocking.py`).
   - Scores pairs via `score_pair()` (`backend/app/matching/scoring.py`) using weights in `backend/app/matching_config.yaml`.
   - Clusters records via union-find and auto-links records scoring `>= 9.0` with corroboration directly onto an existing `beneficiary` (`match_status='auto_linked'`).
   - Creates `match_candidate` rows (`status='pending'`) for pairs in the review range (`5.5 <= score < 9.0`) or blocked master merges.
3. **Master Record Rebuild, Merge, Unmerge, Unlink (`backend/app/matching/masters.py`)**
   - `merge(db, from_id, into_id, user_id, reason)`: moves `SourceRecord`s, manual `Enrollment`s, non-derived `Event`s, `NextStageSuggestion`s, `Notification`s, and `MatchCandidate`s to `into_id`, marks `from_id` as `status='merged', merged_into_id=into_id`, creates a `MergeLog` snapshot, calls `rebuild_master()`, and writes to `audit_log`.
   - `unmerge(db, log_id, user_id)`: restores `from_id` from `MergeLog.snapshot`, resets `match_candidate`s to `pending`, rebuilds both masters.
   - `unlink_record(db, record_id, user_id)`: detaches one `SourceRecord` into a new master and creates a `rejected` `MatchCandidate` pair.
4. **API Endpoints (`backend/app/api/review.py`, `backend/app/api/beneficiaries.py`, `backend/app/api/ingest.py`)**
   - `/api/review-queue/{id}/decision` (`same | different | skip`)
   - `/api/beneficiaries/{id}/merge`
   - `/api/merges/{id}/undo`
   - `/api/source-records/{id}/unlink`
   - `/api/ingest/manual` and `/api/ingest/manual/check`

---

## 2. Flaws Identified in Existing Merging Logic

1. **Auto-merging on manual / field entry without PM approval:**
   - `/api/ingest/manual` calls `run_pipeline()` -> `process_batch()`, which **automatically merges** (`auto_linked`) a newly entered beneficiary into an existing `beneficiary` whenever `score >= 9.0`, bypassing human/PM review.
   - When a Field Operator enters a beneficiary, there should be **no auto-merge** of profiles: only an exact `(source_db, source_id)` lookup in `identity_links` should link directly to an existing canonical beneficiary; potential duplicates on `(phone + dob)` or `(name + dob + centre)` must create a `pending` row in `merge_requests` for a Project Manager (or Admin) to accept or reject.
2. **No `identity_links` provenance table keyed by `(source_db, source_id)`:**
   - Source IDs are tracked via `source_record` + `identifier`, not via a dedicated `identity_links` table with primary key `(source_db, source_id)` mapping each external/project source record to `canonical_beneficiary_id` and `match_score`.
   - Direct manual entries created outside `source_record` (or across projects with `source_db`/`source_id`) had no unified `identity_links` check before profile creation.
3. **Rejection memory gap on re-entry / new `source_record`:**
   - `_rejected_pairs()` in `matching/engine.py` only checks `MatchCandidate.record_a_id` and `record_b_id` (specific `source_record.id`s). If a beneficiary is re-entered (creating a new record ID) or compared by beneficiary IDs, the previously rejected pair can be suggested again.
   - In `merge_requests`, rejections must suppress re-suggesting the same `(primary_beneficiary_id, duplicate_beneficiary_id)` pair unless the underlying beneficiary data (`full_name`, `dob`, `phone`, `centre`) has changed since rejection.
4. **No `merge_requests` workflow or project-scoped PM review:**
   - `match_candidate` is global and Admin-only; there is no `merge_requests` table (`primary_beneficiary_id`, `duplicate_beneficiary_id`, `match_score`, `reason`, `status`, `requested_by`, `reviewed_by`, `created_at`, `reviewed_at`) scoped to projects a Project Manager manages.
5. **Unmerge not restricted to Admin and did not update `identity_links` / `app_logs`:**
   - Existing `unmerge()` used `MergeLog` only and was gated only by the v1 `admin_required` dependency (no `identity_links` row removal, no `app_logs` entry with `old_value`/`new_value` JSONB).
   - Unmerge must be **Admin-only** (`403` for Project Manager and Field Operator), remove one `identity_links` row, and restore separate active profiles without deleting any beneficiary, enrollment, or milestone data.
6. **Potential funnel / enrollment double-counting when manual enrollments or uncollapsed enrollments exist:**
   - `rebuild_master()` collapses `Enrollment` rows that have `source_record_id` matching the same `(portal_id, portal_record_id)`, **but** manual enrollments (`source_record_id IS NULL`) or enrollments from two different projects/sources under the same program were not deduplicated in status counts, and `milestones` needed to be moved cleanly alongside `enrollments` to the canonical beneficiary without losing `source_db`/`source_id` provenance.
   - Funnel counts must always count `COUNT(DISTINCT beneficiary_id)` over `status = 'active'` beneficiaries so merged beneficiaries are never double-counted.
7. **Incomplete change logging (`app_logs`):**
   - `audit_log` records high-level actions (`detail`), but lacks structured `table_name`, `record_id`, `old_value` (JSONB), and `new_value` (JSONB) in `app_logs`.

---

## 3. Fixes Implemented

1. **New Schema Entities (`backend/app/models.py` + Alembic migration):**
   - `projects`, `project_assignments`, `milestones`, `identity_links` (PK `source_db, source_id`), `merge_requests`, and `app_logs` (`old_value`/`new_value` JSONB on Postgres, JSON on SQLite).
2. **Field Entry & Duplicate Detection Flow (`backend/app/matching/merge_requests.py`):**
   - Step 1: Check `identity_links` for `(source_db, source_id)`. If found, attach new enrollment/milestone to `canonical_beneficiary_id` without creating a duplicate beneficiary.
   - Step 2: Otherwise, create the beneficiary + initial `identity_links` row + `enrollment` + `milestone`, then check active beneficiaries for:
     - **Tier 1 (`phone + dob`)**: exact normalized phone + exact DOB -> `match_score = 0.95`.
     - **Tier 2 (`name + dob + centre`)**: normalized/high-similarity name (`>= 0.88`) + exact DOB + matching centre/district -> `match_score = 0.85`.
   - Step 3: **Never auto-merge.** If a high match is found and no active `pending` or unchanged `rejected` `merge_requests` row exists for the pair, create a `merge_requests` row (`status = 'pending'`) with a data fingerprint so PMs see the suggestion.
3. **PM / Admin Review (`POST /api/merge-requests/{id}/accept`, `/reject`):**
   - **Accept**: Updates `identity_links` so both source IDs point to `canonical_beneficiary_id = primary_beneficiary_id`, moves `enrollments`, `milestones`, `source_records`, `events`, `suggestions`, and `notifications` to `primary_beneficiary_id`, keeps `source_db`/`source_id` on enrollments/links for provenance, marks duplicate beneficiary `status = 'merged', merged_into_id = primary_beneficiary_id`, creates a `MergeLog` snapshot for lossless unmerge, marks `merge_requests.status = 'approved'`, and writes to `app_logs` + `audit_log`.
   - **Reject**: Marks `merge_requests.status = 'rejected'` with `reviewed_by`, `reviewed_at`, and pair `data_fingerprint` so the same pair is never re-suggested unless beneficiary data changes.
4. **Admin-Only Unmerge (`POST /api/merge-requests/{id}/unmerge` & `POST /api/merges/{id}/undo`):**
   - Restricted strictly to `admin` (`403` for `project_manager` and `field_operator`).
   - Removes one `identity_links` row (detaching the merged source from `primary_beneficiary_id`), restores `duplicate_beneficiary.status = 'active'`, `merged_into_id = NULL`, restores its enrollments and milestones from the `MergeLog` snapshot without deleting any records, updates `merge_requests` / `MergeLog`, and logs `unmerge` in `app_logs` + `audit_log`.
5. **Funnel Deduplication:**
   - All dashboard funnel queries (`admin`, `pm`, `field`) count distinct `beneficiary_id` where `beneficiary.status == 'active'`, guaranteeing merged beneficiaries are counted once.
6. **Preservation of Batch Pipeline & Direct Entry:**
   - Existing `process_batch` (`backend/app/matching/engine.py`) for batch spreadsheet/portal-API/direct (`DIRECT` portal via `+ Add person`) workflows continues to work cleanly and also records `app_logs` on merge/unmerge so no existing features break; Field Operators entering beneficiaries via `/api/projects/{id}/beneficiaries` or `+ Add person` (which requires an assigned `project_id`) route through the non-auto-merge `identity_links` + `merge_requests` workflow.

