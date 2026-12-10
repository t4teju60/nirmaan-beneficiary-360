# Progress log

## Milestone 0 — Repo scaffold
- FastAPI backend skeleton (`backend/app`), SQLAlchemy models for every table in plan section 5, JWT auth with a role-aware dependency (`require_role`), seeded admin (`admin@nirmaan.local` / `ADMIN_PASSWORD`).
- In-process job worker polling a `job` table (no Celery/Redis).
- React + TypeScript + Vite + Tailwind + TanStack Query frontend with login and app shell.
- `Makefile` (`make dev`, `make seed`, `make test`, `make test-quality`), `docker-compose.yml` (Postgres, backend, frontend), `.env.example`.
- Tests: login, bad password, auth required, health.

## Milestone 1 — Synthetic data generator
- `datagen/generate.py` (deterministic, `--seed 42`, `--n 3000`): true population with households/twins, regional names with common-name sampling, districts/villages with spelling variants, contacts, synthetic Aadhaar; journey archetypes in the plan's proportions; per-portal exports with each portal's own schema, ID format and omissions; per-record noise at the plan's rates; spreadsheet messiness.
- Outputs under `datagen/out/` incl. `truth/`, `config/column_mappings.json`, and `README.md` listing every planted edge case with counts.
- Planted counts at N=3000 (seed 42): 494 sibling pairs, 18 twin pairs, 36 same-name groups, 70 phone changes, 30 no-contact-overlap people, 450 age-only hiring records with a DOB record, 18 married-name changes, 774 eligible-not-enrolled.
- Fixture set: same generator with `--n 200` (`make fixtures`, and generated on the fly by tests).
- Tests: determinism, every 12.6 minimum, truth coverage, messiness, fixture scaling.

## Milestone 2 — DB models, migrations, seed
- Alembic initial migration for all tables; `python -m app.cli migrate` / `seed-reference` (idempotent).
- Seeded: 3 portals (field schemas, hashed API keys), 3 programs (SA, SD, IH), 3 default eligibility rules, 4 templates x 3 channels x 3 languages (en/hi/kn), default column mappings, admin user.
- Tests: upgrade on SQLite and PostgreSQL (`PG_TEST_URL`), schema == models (autogenerate diff is empty), seeding idempotent.

## Milestone 3 — Normalization library
- `app/normalize`: names (honorifics, s/o-d/o noise, initials, transliteration variant map + phonetic simplification, sorted-token key, Double Metaphone), phones (+91/0 prefixes, numeric cells, scientific notation, fake numbers), email, DOB (day-first, 2-digit years, Excel serials/cells, year-only, age-only), gender, district gazetteer (fuzzy), village canonical form, free-text address parsing, Aadhaar (salted SHA-256 + last 4 only), education ordinal scale, status vocabularies.
- `normalize_record` produces `normalized_json` plus row warnings/errors.
- 174 table-driven tests; 94% line coverage of `app/normalize`.

## Milestone 4 — Spreadsheet ingestion
- `app/ingest/spreadsheet.py`: CSV/XLSX parsing tolerant of title rows, merged cells (filled from the top-left value), blank rows, totals rows, numeric phones, scientific notation, mixed dates; header auto-detection; fuzzy header -> canonical field suggestion (exactly reproduces the expected mapping for all five synthetic files, including the renamed 2024 headers).
- `app/ingest/pipeline.py`: shared pipeline for every mode (normalize -> stage idempotently on (portal, portal ID, content hash) -> match -> enqueue suggestion refresh), live progress in `ingestion_job.stats`, row errors kept for the downloadable error CSV. Aadhaar masked in `raw_json`.
- API: `POST /api/ingest/spreadsheet/preview|commit` (saved mappings auto-applied), `POST /api/ingest/manual` + `/manual/check` (live duplicate hints), `POST /api/ingest/{portal}/records` (per-portal hashed API key), `GET /api/ingestion-jobs[/{id}[/errors.csv]]`.
- Tests: messy parsing, merged cells, mapping suggestions, preview/commit/idempotent re-upload, error CSV, all portals end to end, Aadhaar never stored, API push auth + idempotency, manual entry with duplicate hint.

## Milestone 5 — Matcher
- Blocking keys (phone, email, Aadhaar hash, metaphone+birth year, last-token/guardian metaphone+district, sorted-key prefix+DOB, portal ID) in `record_block_key`.
- Evidence scoring with explanations (`matching_config.yaml`), name similarity = max(JW on sorted keys, token-set ratio, phonetic overlap), initials-aware signal, common-name frequency down-weighting, household sibling/twin guards, hard conflicts, independent-corroboration rule.
- Batch clustering via union-find in a content-defined order (order independent), refusing unions with conflicting members or between two existing masters; review candidates (best per cluster pair, top 3 per record, look-alikes of already auto-linked records dropped).
- Golden record rebuild with survivorship, identifiers with first/last seen, one enrollment per portal record ID, derived timeline events. Merge (snapshot) / unmerge / unlink, all audited.
- APIs: review queue (side-by-side, field status, evidence, same/different/skip), beneficiaries (typo-tolerant search, profile, timeline, merge, undo, unlink, audited reveal/export, manual enrollment).
- `datagen/evaluate.py` + `docs/MATCHING_REPORT.md`: auto precision 0.9994, recall (auto+review) 0.973, 0 sibling/twin auto-merges, review queue 8.7%.

## Milestone 6 — Eligibility engine and suggestions
- `app/eligibility/evaluator.py`: safe JSON rule evaluator (all/any/not, 14 operators, dotted field paths, validation, per-leaf trace). No `eval`.
- `app/eligibility/engine.py`: context per beneficiary (age as of `AS_OF_DATE`, education ordinal, district, gender, enrollments per program, current enrollment of the rule's source program, months since exit, certification, program data); idempotent refresh (one live suggestion per beneficiary + target program; open suggestions update in place on rule version changes; auto-closed when the person enrolls; auto-dismissed when no longer eligible); human-readable reasons; `suggested` timeline events. Runs on demand, after every ingestion job, after merges, and nightly via the worker.
- API: `GET /api/suggestions`, `POST /api/suggestions/refresh`, `PATCH /api/suggestions/{id}` (workflow transitions; `enrolled` prompts enrollment creation), `GET/PUT/POST /api/eligibility-rules`, `POST /api/eligibility-rules/test`. Reasons hidden without cross-program consent.
- Evaluation now replays an oracle reviewer through the real review/merge code. Suggestions after review: precision 0.948, recall 0.981 (before review 0.724 / 0.982: false positives are people still split across two masters). This exposed and fixed a bug collapsing duplicate enrollments when two masters holding the same portal record are merged.

## Milestone 7 — Frontend core
- Shared UI kit (`components/ui.tsx`): cards, badges/status badges, program chips, pagination, modal, stat tiles, spinner/error/empty states, date formatting, debounced input.
- Beneficiaries: typo-tolerant search (name, phone, portal ID, NOP ID, email), filters (program, district, in 2+ programs) kept in the URL, masked phones, CSV export.
- Profile: details with audited contact reveal, consent and language controls, cross-program journey strip, unified timeline, linked source records with unlink (inline confirm), identifiers with first/last seen, suggestions, message history, merges with unmerge, merge-another dialog, audit trail, "possible duplicate in review" link.
- Review queue: score-range filter, pair list, side-by-side comparison with field colouring (match/near/conflict/missing), evidence with weights, Same / Different / Skip advancing to the next pair.
- Vitest unit tests for UI helpers. `AS_OF_DATE=2025-06-30` exported by the Makefile so the demo matches the synthetic timeline.

## Milestone 8 — Ingestion UI
- Spreadsheet wizard: portal + file → header row / skipped rows / mapping source (suggested or saved) → editable column mapping with required/duplicate checks → cleaned 20-row preview with per-row errors and warnings and totals → import with optional "save mapping as" → live progress (polls the job; normalizing → matching → done) and result counts (read, errors, already imported, linked, review, new) with error-CSV download and links to review/beneficiaries.
- Manual entry: portal-specific fields from `portal.field_schema`, live "possible existing person" panel (debounced `manual/check`, scores + evidence), save runs the same pipeline.
- Import history with expandable job details and error downloads.
- Verified live: the two held-back demo files upload through the worker in ~4 s each (2024 school file: renamed headers mapped by suggestion; skills batch B: saved mapping applied).

## Milestone 9 — Scanned records (OCR)
- `datagen/scans.py`: 40 single-person forms + 6 register pages (12-15 rows) rendered with Pillow from the same ground-truth people (print or handwriting-style font; rotation, blur, speckle, uneven contrast, shadow edge; ~20% heavy degradation incl. JPEG artefacts) + `ocr_ground_truth.json` (keyed by file and sha256).
- `app/ocr/`: `OcrEngine` interface (`extract(image) -> {text, words, confidences}`), `TesseractEngine` (TSV words), `MockOcrEngine` (lays out the ground truth as words so the real extraction code runs). Preprocessing: grayscale, projection-profile deskew, median denoise, ruling-line removal (kept greyscale: Tesseract's own binarization beat adaptive thresholding by ~30 points), horizontal ruling-line positions for register row segmentation. Extraction: fuzzy label matching for forms; register header detection + data-driven column clustering + ruling-line row bands; per-field confidence = mean word confidence x validity (phone/date/district/gender checks); '/'-read-as-1 date repair.
- Worker job `ocr_process`; API: `POST /api/ingest/ocr/upload` (PNG/JPG/PDF, type+magic-byte checked, size-limited, stored under `storage/ocr` outside the web root), `GET /api/ocr/documents[/{id}[/image]]`, `POST /api/ocr/{id}/verify` (approve with edits / reject). Only approved records become `source_record`s (`source_mode=ocr`, lowest survivorship rank) and go through matching.
- UI: upload + document list; verification screen (image left with zoom, editable fields right, low-confidence fields highlighted, per-row include for registers, program/portal choice, result links).
- `datagen/ocr_eval.py` -> `docs/OCR_REPORT.md` (report only): layout detected 46/46; printed forms 97.9% field accuracy; handwriting-font forms 76.6% with 82% of wrong fields flagged.

## Milestone 10 — Notifications
- `app/notify/adapters.py`: `ConsoleAdapter` (default), `SmtpEmailAdapter` (active when `SMTP_HOST` is set), SMS/WhatsApp provider stubs (active when `SMS_PROVIDER` / `WHATSAPP_PROVIDER` are set).
- `app/notify/service.py`: recipient resolution (minors and people without own contact -> guardian, recorded as `recipient_type`), `{{variable}}` templates per language with English fallback, campaign planning with skip reasons (no consent, no contact, opted out, same template within `DEDUPE_WINDOW_DAYS`), background sending with rate limiting (`SEND_RATE_PER_SECOND`), `DRY_RUN=true` by default, failures recorded and retryable, `contacted` timeline events, open suggestions move to `contacted`. Everything audited.
- API: campaign preview (3 rendered samples + counts by skip reason) and send, campaign detail with per-message delivery status, retry (per message or per campaign), templates list/edit, opt-out list add/remove.
- UI: Suggestions (status tabs, filters, selection, workflow actions, re-run eligibility, compose -> preview -> confirm), Messages & campaigns (delivery status, retry failed, opt-outs).

## Milestone 11 — Dashboard
- `GET /api/dashboard?program&district&date_from&date_to`: KPIs (unique beneficiaries, source records and per portal, people in 2+ programs, active enrollments, open suggestions, review queue, messages this month, invalid phones), journey flows (SA→SD, SA→IH, drop-offs, still active, completed-not-yet-next) + eligible-not-enrolled per target program, monthly enrollment trend per program, status per program, data quality per portal (missing phone/DOB/guardian, exact DOB, invalid phones), link mix (auto / reviewed / new / pending), OCR approval rate, district breakdown, recent activity from the audit log.
- UI: filter bar, KPI tiles linking to the work queues, Sankey journey, trend line, stacked status bars, data-quality table + link-mix bar, district bars, activity feed.
- Test: dashboard totals reconcile with table counts (beneficiaries = sum over districts, records = sum over portals = sum over link statuses, status totals = enrollments) and filters narrow consistently.

## Milestone 12 — Settings and audit log
- API: `GET /api/settings/programs` (programs + portals), `PUT /api/settings/programs/{id}`, `POST /api/settings/portals/{code}/rotate-key` (shown once, stored hashed), `GET/PUT/DELETE /api/settings/matching` (thresholds, weights, guards as runtime overrides with validation; reset to file defaults), `GET/PUT/DELETE /api/settings/mappings`, `GET /api/audit-log` (filters: action, entity, user, date range).
- UI: Settings tabs — programs & portals (API key rotation), eligibility rules editor (JSON with validation, versioning, active toggle, "test against beneficiary" with per-condition trace, re-run suggestions), matching thresholds and weights, message templates per channel/language, saved column mappings. Audit-log viewer with filters and links to the affected records.
- Fix: matching overrides saved in a fresh session were not visible until flushed.

## Milestone 13 — Hardening and docs
- Login throttling (10 failures / 5 min per email), security headers and `no-store` on API responses, startup warning when development secrets are in use.
- `README.md`, `docs/DEMO.md` (the plan's 8-step demo against the seeded data), `make demo-pointers` (prints the exact records to open per step), `make ocr-eval`.
- Final quality gate on N=3000: auto precision 0.9994, recall 0.973, 0 sibling/twin auto-merges, review queue 8.7%, suggestions precision 0.948 / recall 0.981 after review — all PASS (`docs/MATCHING_REPORT.md`).
- Not built: Playwright end-to-end tests (optional in the plan); the API is covered by pytest integration tests and the UI by type-checking, Vitest unit tests and a manual run.

## Milestone 14 — 3-role RBAC, projects, merge requests, direct entry & responsive UI
- **Schema & migrations (`9b1c2d3e4f5a`)**: added `projects`, `project_assignments`, `milestones`, `identity_links` (composite PK `source_db, source_id`), `merge_requests`, and `app_logs` (`JSONB` on Postgres / `JSON` on SQLite), extended `app_user` (`name`, widened `role`), `beneficiary` (`created_by`), and `enrollment` (`project_id`, `end_date`, `source_db`, `source_id`, `created_at`), plus SQL compatibility views (`users`, `beneficiaries`, `programs`, `enrollments`).
- **RBAC & project scoping**: implemented `admin`, `project_manager`, and `field_operator` roles (`backend/app/security.py`), user/role management (`/api/users`), project & Field Operator assignment APIs (`/api/projects`), and project-scoped access across beneficiaries, review queue, suggestions, and dashboards.
- **Field-entry deduplication & Admin unmerge (`backend/app/matching/merge_requests.py`)**: checks `identity_links` first, detects `phone + dob` and `name + dob + centre` duplicates into `pending` `merge_requests` without auto-merging, tracks rejection fingerprints so rejected pairs stay suppressed unless data changes, moves enrollments/milestones with provenance on accept, logs to `app_logs`, and restricts unmerge to Admins.
- **Direct entry (`DIRECT` portal) & responsive UI**: added the `DIRECT` portal for people not yet enrolled in any program, `+ Add person` and `Bulk upload` modals (`AddData.tsx`), responsive mobile/desktop shell (`Layout.tsx`), Admin Overview (`/dashboard/admin`), Admin console (`/admin`), PM dashboard (`/dashboard/pm`), Field dashboard (`/dashboard/field`), `/users`, `/projects`, and `/merge-requests`.
- **Seeding & local testing**: added `make seed-local` (`python -m app.cli seed-local`), `ROLES_MAPPING.md`, `MERGE_AUDIT.md`, and `README_LOCAL_TESTING.md`.
