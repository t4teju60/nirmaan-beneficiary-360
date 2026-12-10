# Design decisions

Decisions made where the plan was silent. Newest at the bottom of each section.

## Scaffold
- **Local dev without Docker.** `make dev` uses a local `.venv` and SQLite (`backend/nirmaan.db`); `docker-compose up` uses PostgreSQL. Same models and migrations for both (Alembic `render_as_batch=True` so SQLite ALTERs work).
- **Auth.** JWT bearer tokens (HS256) stored in `localStorage`; bcrypt password hashes. `require_role(...)` is the single extension point for future roles.
- **Background jobs.** A `job` table polled every second by a daemon thread started in the FastAPI lifespan (`RUN_WORKER=true`). The same `run_pending()` drains the queue synchronously in tests and CLI scripts. A nightly `refresh_suggestions` job is enqueued at `NIGHTLY_HOUR`.
- **Extra tables** beyond plan section 5: `record_block_key` (blocking index), `app_setting` (runtime-tunable thresholds), `opt_out` (messaging opt-out list), `job` (worker queue). `portal.api_key_hash` stores the hashed per-portal API key.
- **Eligibility reference date.** `AS_OF_DATE` (empty = today) so the synthetic timeline can be replayed deterministically by the evaluator.

## Synthetic data
- **Timeline date** fixed at 2025-06-30 (`--as-of`) so output is deterministic. The school 2022 file is a snapshot at 2022-06-30; students still active then re-appear in the 2024 file with the same Student ID and an updated status.
- **Enrollment status columns.** The plan's portal column lists have no enrollment status/dates, which the eligibility engine and dashboard need, so each portal export also has them in its own vocabulary: School `Admission Date`/`Programme Status` (Studying/Passed Out/Dropout)/`Exit Date`/`Academic Year`; Skills `Batch Start`/`Batch End`/`Status` (Ongoing/Completed/Dropped); Hiring `Retention Status` (Active/Retained 12M/Left)/`Exit Date`.
- **2024 school CSV uses different header names** (`Name of Student`, `Father's Name`, `Parent Mobile No.`) to exercise automatic column mapping.
- **School types.** Adopted schools are either higher-primary (SA ends at class 7) or high schools (SA ends at class 10). This lets "SA only, completed" people exist without automatically being eligible for skilling.
- **Ground-truth eligibility** (`datagen/truth_rules.py`) is computed independently from noise-free data using the same rule semantics as the seeded app rules; "education" is the highest level any program recorded (what a perfect linker could know).
- **Synthetic identifiers.** Aadhaar-like numbers use prefix `00` (never valid for real Aadhaar); emails use `example.*` domains.
- Status mix is per final enrollment (65/20/15); intermediate enrollments of multi-stage journeys are completed by construction, so the overall mix is ~79/13/8.

## Normalization
- **Double Metaphone** comes from the `metaphone` package (jellyfish only ships single Metaphone).
- **Education ordinal scale:** Class N -> N, ITI -> 11, Diploma -> 13, Graduate -> 15, Post-graduate -> 16.
- **Age-only DOB:** approximate birth year from the record's reference date (start/joining date, else ingestion date); stored as July 1 of that year with `dob_precision=age_only`.
- **Two-digit years** pivot on the current year (`yy <= current yy` -> 20yy).
- **Aadhaar:** only 12-digit length is validated (the synthetic `00` prefix would fail real Verhoeff checks). Raw values are masked to `XXXX-XXXX-1234` in `raw_json`, previews and error CSVs; only the salted hash and last 4 are kept.
- **District gazetteer** is the 31 Karnataka districts with old names/HQ city aliases; unknown districts are kept title-cased. Hiring-portal `City` is used as the district when nothing else is known.

## Matching
- **Every record always has a master.** A record whose best match is in the review range gets its own provisional master (so it is visible, searchable and counted) plus a pending `match_candidate`; "Same person" merges the two masters (newer into older, via `merge_log`, so it can be undone), "Different people" keeps them apart and is remembered as a rejected record pair.
- **Clustering is batch union-find**, strongest auto edges first, in an order defined by record content (portal, portal ID, content hash), so shuffling rows inside a file does not change clusters. A union is refused if any cross pair hard-conflicts, triggers the household guard, or scores below `cluster_conflict`; auto edges between two *existing* masters go to review instead of merging silently.
- **Weights beyond the plan's table** (all in `matching_config.yaml`): `portal_id_equal +8` (same portal + same ID, re-exports), `dob_year_typo +2` (same day/month, year off by one), `age_conflict -3`, `guardian_conflict -1`, `name_common` (frequency down-weighting: -0.8 per doubling above 3 records sharing the name key, capped at 2.5), `twin_guard -10`.
- **Two full DOBs that disagree are a conflict** unless they are a day/month swap, a year typo, or differ only in the day (`dob_same_year`). "Same year" / "within one year" apply when one side has year or age precision.
- **Household guard**: two of {guardian name, phone, village} agree. Twins (same exact DOB) are guarded when the distinguishing name parts have edit-distance similarity < 0.6; siblings (DOB not agreeing) when < 0.75. Distinguishing parts = tokens left after removing shared family tokens. Guarded pairs never auto-link and drop below the review threshold; shared household phone/guardian don't count as corroboration.
- **Hiring-portal City** is a work location: it can add `district_equal` but never `district_conflict`.
- **Review threshold tuned to 5.5** (plan default 5.0): name + age + gender alone (5.0) is too weak; at 5.0 the queue was 14% of records with 42% true matches; at 5.5 it is 8.7% with 65% true matches and recall stays 0.97.
- **Review-queue pruning**: a record already auto-linked keeps only review candidates that were blocked auto-links; at most 3 candidates per record.
- **Enrollment collapse**: records with the same (portal, portal ID) form one enrollment; the most advanced status (terminal > active), then latest exit/record date, wins.

## Reference date
- **`AS_OF_DATE`** fixes "today" for age and eligibility calculations. The synthetic world is generated as of 2025-06-30, so the Makefile exports `AS_OF_DATE=2025-06-30` for `make seed` / `make dev` / `make eval`; ground-truth eligibility in `datagen/out/truth` uses the same date. In a real deployment leave it empty (= today).

## OCR
- **Scanned records get synthetic portal IDs** `SCAN-<document>-<row>` under the portal of the program written on the form (the reviewer can change it). They have no portal ID in common with spreadsheets, so they link only through name/DOB/phone/guardian/village evidence, exactly like a real paper form would.
- **Greyscale, not binarized, input to Tesseract**; ruling lines are painted out. Register rows come from detected horizontal ruling lines when present, falling back to text-line grouping.
- **If Tesseract is not installed** the app falls back to the mock engine with a warning (unknown images then extract nothing and are typed in on the verification screen).

## Roles merge and direct entry (Dec 2026)

- **Role-based commit (df283d4) merged without its unrelated changes.** The root `package.json` was dropped (`make` stays the one entry point; role data is `make seed-local`, which `make seed` also runs). `.env.example` keeps SQLite as the default. `SECRET_KEY` stays the only name for the JWT secret.
- **Admin landing page is the simplified Overview** (`/dashboard/admin`). The role commit's admin page, with user, project and merge-request governance, is now the **Admin console** at `/admin`.
- **"Direct entry" source (`DIRECT` portal) for people who are in no program yet.** It has no program attached, so its records add identity details but create no enrollment. They still go through matching, so a later school, skills or hiring record links to the same person.
- **Add person / Bulk upload buttons.** They are on Beneficiaries, the Overview and the PM dashboard. Add person is a single form with a live "already in the system?" panel; Field Operators must pick one of their projects. Bulk upload (Admin and PM only) asks for a program and a file, offers a blank template, and goes straight to the column-matching step of the existing import wizard.
