# Nirmaan One: Lifecycle Beneficiary Tracking System
## Build plan and synthetic data specification (hand this to Claude Code)

> **Instruction to the coding agent:** Build the system described below, in the milestone order given in section 14. Make reasonable decisions where the spec is silent and record them in `docs/DECISIONS.md`. Commit at the end of every milestone. Run the tests before moving on. Do not stop to ask questions unless something is truly blocking; the requirements below are final.

---

## 1. Problem and goal

Nirmaan runs several programs (School Adoption, Skill Development, Impact Hiring). Each runs on its **own portal** with its **own beneficiary ID** and its **own input fields** (e.g. the school portal does not collect email; the skills portal does). There is no combined ID, and Aadhaar cannot always be collected.

Build **Nirmaan One**, a platform that:

1. **Ingests** beneficiary data from many input modes (spreadsheets, manual forms, scanned paper records via OCR, API push from portals).
2. **Links** records from different portals that belong to the same real person, **without relying on any single identifier**, producing one master beneficiary with a lifecycle timeline.
3. **Identifies next-stage candidates** (e.g. a school-adoption student who is now eligible for skilling).
4. **Sends updates/invitations** to those candidates (or their guardians).
5. Gives an **admin** a dashboard of the whole system.

## 2. Final assumptions (treat as requirements)

- **Programs and typical order:** School Adoption (SA) -> Skill Development (SD) -> Impact Hiring (IH). People may enter at any stage, and may be in more than one program at once. Programs are data, not code, so more can be added.
- **Portals:** one portal per program (School Portal, Skills Portal, Hiring Portal). Each has its own ID format and field set. A portal-specific ID is stored as an identifier, never as the master key.
- **No guaranteed common identifier.** Aadhaar is optional. If provided, store only a salted hash and the last 4 digits, never the raw number. Matching must work with **no** Aadhaar, using combinations of weaker signals.
- **Single user role for v1: Admin**, who sees everything. Design the auth layer so roles can be added later.
- **Minors:** many beneficiaries are children. Store guardian name and contact. Messages to minors go to the guardian's phone/email.
- **Humans stay in the loop.** The system suggests links and next-stage candidates. Uncertain matches go to a review queue. OCR output must be verified by a human before it is committed. Nothing auto-enrolls anyone.
- **Scale:** up to tens of thousands of beneficiaries. A relational database is enough.
- **Languages:** UI in English. Names and addresses may be in Latin-transliterated Indian languages. Message templates can be written in English, Hindi and Kannada (store as per-language template variants).
- **Outbound messaging is mocked by default.** Real providers (SMS, WhatsApp, email) are pluggable adapters behind an interface, off unless configured through env vars.

## 3. Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.11+, FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2 |
| DB | PostgreSQL via docker-compose; SQLite supported for quick local dev (same models) |
| Background jobs | A simple in-process job runner (FastAPI BackgroundTasks / a `jobs` table polled by a worker thread). No Celery or Redis. |
| Matching | `rapidfuzz` (Jaro-Winkler, token-sort ratio), `jellyfish` (Double Metaphone / Soundex), custom Indian-name normalizer |
| Spreadsheets | `pandas`, `openpyxl` |
| OCR | `pytesseract` + Tesseract (with `opencv-python` preprocessing), behind an `OcrEngine` interface so another engine (e.g. a vision-LLM) can be plugged in |
| Frontend | React + TypeScript + Vite, Tailwind, TanStack Query, Recharts |
| Tests | pytest (backend), Vitest (a few frontend tests), one Playwright smoke test if time allows |
| Packaging | `docker-compose up` brings up db, backend, frontend. Provide a `Makefile` with `make seed`, `make test`, `make dev`. |

## 4. System architecture

```
 Input modes                 Ingestion pipeline                         Core
 -----------                 ------------------                         ----
 Spreadsheet (CSV/XLSX) --\
 Manual entry form -------+--> source_record (raw, staged, per portal)
 Scanned paper (OCR) -----+        |
 Portal API push ---------/        v
                            normalize (names, phones, dates, places)
                                   |
                                   v
                            candidate generation (blocking)
                                   |
                                   v
                            pair scoring (weighted evidence + explanations)
                                   |
                  +----------------+-----------------+
                  v                v                 v
             auto-link        review queue      create new master
                  \                |                 /
                   v               v                v
                   MASTER BENEFICIARY  <-- identifiers, enrollments, events
                                   |
                       eligibility engine --> next-stage suggestions
                                   |
                       notification service --> outbox --> channel adapters
                                   |
                         admin dashboard + audit log
```

Key principle: **raw source records are immutable.** The master beneficiary is a derived "golden record" that can be rebuilt, merged and unmerged at any time from the source records plus the link decisions.

## 5. Data model

Use these tables (names are indicative; add indexes on every FK and on all normalized match fields).

**Reference/config**
- `portal` (id, code, name, id_prefix, field_schema JSON describing which fields this portal collects)
- `program` (id, code, name, stage_order, portal_id, description)
- `eligibility_rule` (id, from_program_id nullable, to_program_id, rule_json, active, version). `from_program_id` is null for rules that apply regardless of the current program.
- `message_template` (id, code, channel, language, subject, body, variables JSON)
- `column_mapping` (id, portal_id, name, mapping_json, created_at). Saved spreadsheet mappings so repeat uploads are one click.

**Ingestion**
- `ingestion_job` (id, mode [spreadsheet|manual|ocr|api], portal_id, filename, status, stats JSON, created_by, created_at, finished_at)
- `ocr_document` (id, ingestion_job_id, file_path, page_no, raw_text, extracted_json, field_confidences JSON, status [pending_review|verified|rejected], reviewed_by)
- `source_record` (id, ingestion_job_id, portal_id, portal_record_id, raw_json, normalized_json, received_at, match_status [unmatched|auto_linked|pending_review|linked_manual|new_master], master_id nullable, confidence_note). Never updated except for match_status/master_id.

**Master**
- `beneficiary` (id, nirmaan_id like `NOP-000123`, full_name, dob, dob_precision [exact|year|age_only], gender, guardian_name, primary_phone, primary_email, district, village, education_level, consent_cross_program bool, consent_contact bool, preferred_language, status, created_at, updated_at)
- `identifier` (id, beneficiary_id, type [portal_id|phone|email|aadhaar_hash|aadhaar_last4|other], value_normalized, source_record_id, is_primary, first_seen, last_seen). One person can have many phones/emails over time; this is what makes matching robust.
- `enrollment` (id, beneficiary_id, program_id, project_name, status [active|completed|dropped_out|on_hold], start_date, exit_date, outcome, program_data JSON, source_record_id)
- `event` (id, beneficiary_id, enrollment_id nullable, type [enrolled|completed|dropped_out|certified|placed|suggested|contacted|merged|unmerged|note], description, event_date, meta JSON). This powers the timeline.

**Matching**
- `match_candidate` (id, record_a_id, record_b_id or beneficiary_id, score, decision [auto|review|reject], status [pending|confirmed|rejected], evidence JSON [list of {signal, value_a, value_b, weight}], reviewed_by, reviewed_at)
- `merge_log` (id, from_beneficiary_id, into_beneficiary_id, reason, snapshot JSON, created_by, undone_at). The snapshot allows **unmerge**.

**Suggestions and messaging**
- `next_stage_suggestion` (id, beneficiary_id, from_enrollment_id, to_program_id, rule_id, reasons JSON, status [open|contacted|enrolled|declined|dismissed], created_at, updated_at)
- `notification` (id, beneficiary_id, suggestion_id nullable, recipient_type [self|guardian], channel, language, template_id, rendered_body, status [queued|sent|failed|skipped_no_consent|dry_run], provider_message_id, error, scheduled_at, sent_at)
- `campaign` (id, name, template_id, filter_json, created_by, created_at, stats JSON)

**System**
- `app_user` (id, email, password_hash, role [admin], created_at)
- `audit_log` (id, user_id, action, entity_type, entity_id, detail JSON, ts). Log every view of a beneficiary profile, merge, unmerge, send, export and import.

## 6. Ingestion modes

All modes produce `source_record` rows with the portal they came from. The portal decides which fields are expected and how the portal ID looks.

### 6.1 Spreadsheet (CSV, XLSX)
1. Admin picks a portal, uploads a file.
2. Parse tolerant of real-world mess: title rows above the header, merged cells, blank trailing rows, mixed date formats (`dd/mm/yyyy`, `dd-mm-yy`, `2008-03-05`, Excel serials), numbers stored as scientific notation for phones, extra whitespace.
3. Auto-suggest a column mapping by fuzzy-matching headers to canonical fields (`Student Name`, `Name of Candidate`, `Full Name` -> `full_name`). Admin can adjust and **save** the mapping for that portal.
4. Preview the first 20 rows normalized, with warnings (invalid phone, unparseable date, missing name).
5. Commit runs the pipeline in the background and shows live progress (rows read, normalized, auto-linked, queued for review, new, rejected for errors). Row-level errors are downloadable as CSV.
6. Re-uploading the same file must be **idempotent**: dedupe on (portal_id, portal_record_id, content hash).

### 6.2 Manual entry
A form that adapts to the selected portal's `field_schema`. As the admin types name/DOB/phone, show a **live "possible existing person" panel** using the matcher in read-only mode, so duplicates are caught at entry time.

### 6.3 Scanned paper records (OCR)
1. Upload images (JPG/PNG) or PDFs. Two layouts are supported:
   - **Single-person form** (one record per page)
   - **Register page** (a table, one row per person)
2. Pipeline: PDF to images (`pdf2image`), preprocess (grayscale, deskew, denoise, adaptive threshold), run Tesseract, then **field extraction**:
   - Forms: locate fields by label text ("Name", "Date of Birth", "Father/Guardian", "Mobile") using fuzzy label matching and take the text to the right of / below the label.
   - Registers: detect table rows with Tesseract's TSV output and cluster by y-position, then map columns by header row.
3. Every extracted field gets a **confidence score**. Fields below a threshold are highlighted.
4. **Verification screen** (mandatory): scanned image on the left, editable extracted fields on the right, low-confidence fields highlighted, approve / edit / reject. Only approved records become `source_record`s and enter the matching pipeline.
5. Keep the `OcrEngine` interface (`extract(image) -> {text, words[], confidences}`) so another engine can be swapped in. Include a `MockOcrEngine` that returns the known ground truth for the synthetic scans, so tests do not depend on Tesseract accuracy.

### 6.4 Portal API push
`POST /api/ingest/{portal_code}/records` with an API key per portal, accepting a JSON array. Same pipeline and idempotency rules.

## 7. Normalization

Applied to every record before matching, stored in `normalized_json`:

- **Names:** lowercase, strip honorifics (Mr, Mrs, Smt, Shri, Kum, Dr, Master), remove punctuation, collapse spaces, expand/handle initials (`K. Ravi Kumar`, `Ravi Kumar K`), remove very common noise tokens (`s/o`, `d/o`, `w/o`), generate **token sets**, a **sorted-token key**, and **phonetic keys** (Double Metaphone per token). Apply a **transliteration variant map** so these collapse: Mohammed/Mohd/Muhammad/Md, Lakshmi/Laxmi/Lakshmy, Venkata/Venkat/Venkatesh (careful: Venkatesh is a different name; map only the prefix forms), Krishna/Krishnan/Kishan (only where flagged as variants), v<->w, sh<->s, th<->t, ee<->i, oo<->u, double letters.
- **Phone:** strip non-digits, remove `+91`/`0`/`91` prefix, keep the last 10 digits, validate (starts 6-9, length 10). Flag obviously fake numbers (`9999999999`, repeating digits, `1234567890`).
- **Email:** lowercase, trim, basic validation.
- **DOB:** parse to date plus `dob_precision`. Handle year-only and **age-only** (derive an approximate birth year from age and the record's date, with `dob_precision=age_only`).
- **Gender:** map `M/F/Male/Female/Boy/Girl/Other` to canonical.
- **Place:** lowercase, strip suffixes (`village`, `taluk`, `dist`), fuzzy-match against a district list so `Mysuru/Mysore` and `Bengaluru/Bangalore` collapse.
- **Aadhaar:** if present, validate 12 digits, then store `sha256(salt + number)` and the last 4. Discard the raw number immediately.
- **Education level:** map to an ordinal scale (`Class 1`... `Class 12`, `ITI`, `Diploma`, `Graduate`, `Post-graduate`).

## 8. Matching: linking the same person across portals

This is the core of the product. Design it as **evidence accumulation**: no single field decides, and the system explains every decision.

### 8.1 Candidate generation (blocking)
Compare an incoming record only against records that share at least one **blocking key**, to avoid O(n^2):
- exact normalized phone
- exact email
- Aadhaar hash
- (Double Metaphone of first token) + birth year +/- 1
- (Double Metaphone of last/guardian token) + district
- first 3 chars of the sorted-token name key + DOB
- portal ID (only matches records from the same portal, to catch re-uploads)

### 8.2 Pair scoring
Score = sum of weights (log-likelihood-style; make weights a config file `matching_config.yaml`, easy to tune). Every contribution is recorded in the `evidence` JSON so the review UI can show "why".

| Signal | Condition | Weight |
|---|---|---|
| Aadhaar hash | equal / conflicting | +10 / -8 |
| Email | exact | +5 |
| Phone | exact match (see sibling guard below) | +3 |
| Name | similarity >= 0.95 / 0.85-0.95 / 0.70-0.85 / < 0.70 | +4 / +2.5 / +1 / -2 |
| Name (initials aware) | one side has initials that agree with the other's full tokens | +2 |
| DOB | exact / day-month swapped / same year only / year within +/-1 / conflicting | +4 / +2.5 / +1 / +0.5 / -3 |
| Age-only vs DOB | consistent within +/-1 year | +0.5 |
| Guardian name | similarity >= 0.85 | +2.5 |
| Gender | equal / conflicting | +0.5 / -3 |
| Village | equal / fuzzy equal | +1.5 / +1 |
| District | equal / conflicting | +1 / -0.5 (people move) |
| Plausibility | program timeline impossible (e.g. enrolled in Hiring before being born +14) | -5 |

Name similarity = max of: Jaro-Winkler on the sorted-token string, token-set ratio, and a phonetic-token overlap ratio.

### 8.3 Traps the matcher must handle (these are in the synthetic data on purpose)
- **Siblings:** same guardian, same phone, same village, **different first name and different DOB**. They are *not* the same person. Sibling guard: if guardian + phone + village all match but first-name similarity < 0.6 and DOB conflicts, apply a **-6** penalty so a shared household can never auto-link.
- **Twins:** same guardian, phone, village *and* same DOB, different first names. Same guard; never auto-link, send to review only if first-name similarity is high.
- **Common-name collisions:** two unrelated "Ravi Kumar"s in the same district. Name-only agreement must never reach the auto-link threshold. Require at least one independent corroborating signal (DOB, guardian, phone, email, Aadhaar) in addition to the name.
- **Changed phone numbers:** same person, different phone across portals. Name + DOB + guardian must be enough on their own.
- **Name changes:** after marriage the surname may change. Rely on DOB + guardian + phone.
- **Missing fields:** the school portal has no email, the hiring portal may have only age. Missing fields contribute 0, not a penalty. Score thresholds apply to total evidence, so a record with little data lands in review instead of auto-linking.

### 8.4 Decisions
- `score >= AUTO` (default 9.0) **and** passes the "independent corroboration" rule: **auto-link** and tag the link "auto".
- `REVIEW <= score < AUTO` (default 5.0 to 9.0): **review queue**.
- `score < REVIEW`: create a **new master** beneficiary.
- Thresholds live in config and are tuned using the synthetic ground truth (section 12.6).

### 8.5 Clustering and survivorship
- Linking a record to an existing master requires the score against the master's **best-matching member** to pass, and no member may produce a hard conflict (Aadhaar mismatch, or gender plus DOB both conflicting). On hard conflict, route to review.
- The master's displayed fields follow survivorship: most recent non-null value from the most reliable source (manual-verified > spreadsheet > OCR), but **all** values are retained in `identifier` with source and timestamps.
- **Merge** (manual, from review queue or by searching two masters) and **unmerge** (using `merge_log.snapshot`) must both work and be audited.

### 8.6 Review UI
Side-by-side comparison of the two records, fields colored (match / near-match / conflict / missing), the evidence list with weights, and buttons: **Same person**, **Different people**, **Skip**. "Different people" is remembered so the pair never reappears.

## 9. Eligibility engine and next-stage suggestions

- Rules are JSON, evaluated by a small safe evaluator (no `eval`). Example:

```json
{
  "all": [
    {"field": "age", "op": ">=", "value": 16},
    {"field": "education_ordinal", "op": ">=", "value": 10},
    {"field": "current_enrollment.status", "op": "in", "value": ["completed", "dropped_out"]},
    {"field": "has_enrollment_in", "op": "not", "value": "SD"}
  ]
}
```

- Supported fields: age, education_ordinal, district, gender, enrollment status per program, months since exit, certification flags, program_data values.
- Seed default rules:
  - **SA -> SD:** age >= 16, education >= Class 10, SA enrollment completed or exited, not already in SD.
  - **SD -> IH:** SD completed with certification, age >= 18, not already in IH.
  - **SA -> IH** (direct): age >= 18, education >= Class 12, no SD enrollment.
- Run on demand ("Refresh suggestions"), after any ingestion job, and nightly. Creating a suggestion is idempotent per (beneficiary, to_program, rule version).
- Each suggestion stores **human-readable reasons** ("Completed School Adoption in Mar 2025; age 17; Class 10 passed").
- Workflow statuses: open -> contacted -> enrolled / declined / dismissed. Moving to *enrolled* prompts the admin to create the enrollment (and when the portal's new record arrives later, the matcher will link it).
- Consent: suggestions are generated for everyone, but **cross-program details are only shown/used** when `consent_cross_program = true`. Without consent, show only that "a record exists" and block messaging.

## 10. Notifications: sending updates to candidates

- **Recipients:** resolve per beneficiary. If the beneficiary is a minor (age < 18) or has no own phone/email, send to the guardian contact. Record `recipient_type`.
- **Channels:** SMS, WhatsApp, Email. Each is an adapter implementing `send(to, body, subject) -> provider_id`. Provide `ConsoleAdapter` (default, writes to the `notification` table and logs), `SmtpEmailAdapter`, and stubs for an SMS/WhatsApp provider. Real adapters activate only via env vars.
- **Templates:** with variables (`{{name}}`, `{{program_name}}`, `{{guardian_name}}`, `{{apply_link}}`, `{{contact_phone}}`), per language (en/hi/kn) with fallback to English. Seed templates: "You may be eligible for <program>", "Application window opening", "Reminder", "Congratulations on completing <program>".
- **Campaign flow:** admin selects a set (from the suggestions table, with filters) -> picks template and channel -> sees a **preview of 3 rendered messages and the recipient count broken down by skipped reasons** (no consent, no contact, opted out) -> confirms -> messages queue and send in the background with rate limiting.
- **Safety:** `DRY_RUN=true` by default. Respect `consent_contact` and an opt-out list. Never send the same template to the same person twice within a configurable window (default 14 days). Everything lands in `audit_log`.
- Delivery status shown per message, failures retryable.

## 11. Admin dashboard and screens

Single admin login (seeded: `admin@nirmaan.local` / env-provided password). Pages:

1. **Dashboard** (landing)
   - KPI cards: total unique beneficiaries; total source records; records per portal; linked-across-programs count (people in 2+ programs); active enrollments; open next-stage suggestions; review queue size; messages sent this month.
   - **Journey funnel / Sankey:** SA -> SD -> IH flows with counts, drop-offs and "eligible but not enrolled".
   - Enrollment trend over time (by program), status breakdown per program (active/completed/dropped).
   - **Data quality panel:** % records missing phone/DOB/guardian per portal, % auto-linked vs reviewed vs new, OCR approval rate, invalid phone count.
   - Geography: counts by district (table or simple bar chart; no map required).
   - Recent activity feed (imports, merges, campaigns).
   - Global filters: date range, program, district.
2. **Beneficiaries:** search (typo-tolerant: name, phone, any portal ID, Nirmaan ID), filters, table; click for the **profile**.
3. **Beneficiary profile:** master details; **timeline** of all enrollments and events across programs; all identifiers with their portal sources; linked source records (with unlink); suggestions; message history; audit trail; merge / unmerge actions.
4. **Ingest:** tabs for Spreadsheet, Manual, Scanned (OCR), plus job history and error downloads.
5. **OCR verification:** the side-by-side screen from 6.3.
6. **Review queue:** the screen from 8.6, with counts and filters by score range.
7. **Next-stage suggestions:** table with reasons, status filter, bulk-select to start a campaign.
8. **Campaigns and messages:** create, preview, send, history, per-message status.
9. **Settings:** programs and portals, eligibility rules editor (JSON editor with validation and a "test against beneficiary X" button), matching thresholds, message templates, column mappings.
10. **Audit log** viewer.

Design: clean and light, usable on a laptop and tablet. Tables must be paginated server-side.

## 12. Synthetic data generation (build this first)

The data must be realistic enough to stress the matcher, and must carry **ground truth** so match quality can be measured. Put everything in `datagen/`, deterministic with `--seed 42`.

### 12.1 Outputs
```
datagen/out/
  truth/persons.csv                 # ground-truth people (NEVER loaded into the app DB)
  truth/source_to_person.csv        # source_record -> true person id (for evaluation only)
  portals/school_portal_2022.xlsx   # several files per portal, different years/batches
  portals/school_portal_2024.csv
  portals/skills_portal_batchA.xlsx
  portals/skills_portal_batchB.csv
  portals/hiring_portal_2025.xlsx
  scans/forms/form_0001.png ...     # ~40 single-person form images
  scans/registers/register_01.png   # ~6 register-page images
  scans/ocr_ground_truth.json       # expected extraction per image (for MockOcrEngine + tests)
  config/column_mappings.json       # expected mapping per portal
  README.md                         # describes every file and every planted edge case
```

### 12.2 Step 1: generate the true population
Default **N = 3,000** people (configurable). For each person:
- `person_id`, gender (roughly 50/50 with a small "other"), **DOB** such that ages span 8 to 30 across the generated timeline.
- **Names:** build from regional name lists (Karnataka-heavy: Kannada, Telugu, Tamil, Hindi/Urdu, with some Malayalam). Include first names, surnames, and father/guardian names. Use realistic **name-length and structure variety**: single-token names, `Initial + Name` (`K Ravi`), `Name + Initial` (`Ravi K`), `First Middle Last`. Deliberately sample **common names with replacement** (so e.g. 5-10 different people are "Ravi Kumar" or "Lakshmi Devi").
- **Household structure:** group about 25% of people into **families** that share guardian name, village, and often a phone number (siblings), including ~15 **twin pairs** with identical DOB.
- **Location:** 6-8 districts, villages within each, using spelling variants for later noise (`Mysuru/Mysore`, `Bengaluru/Bangalore`, `Tumkur/Tumakuru`).
- **Contact:** own phone for ~40% of those 16 and older, guardian phone for everyone else; email for ~35% of those 16 and older.
- **Aadhaar:** present for ~25% (random 12-digit, never real; generate with a fixed fake prefix, and mark clearly as synthetic).
- **Education:** consistent with age and the school year.

### 12.3 Step 2: assign program journeys
Each person gets one journey archetype, with realistic proportions:

| Archetype | Share |
|---|---|
| SA only (in school, still active or completed) | 38% |
| SA -> SD (completed school program, then skilling) | 17% |
| SA -> SD -> IH | 7% |
| SD only | 14% |
| SD -> IH | 8% |
| IH only (direct) | 4% |
| SA completed, **not yet** in SD but **eligible** (should produce suggestions) | 8% |
| SD completed with certification, **not yet** in IH but eligible | 4% |

For each enrollment: start and exit dates consistent with age and ordering (SD starts **after** SA ends; gaps of 0-24 months), a status (completed ~65%, dropped_out ~20%, active ~15%), a project/batch name, and program-specific data:
- SA: school name, class, attendance %, grade summary.
- SD: course (e.g. Retail, IT-ITES, Healthcare Assistant, Electrician), batch, certification (yes/no), score.
- IH: employer, role, salary band, placement date, retention status.

### 12.4 Step 3: emit per-portal exports (each with a different schema)
One person yields **one source record per portal enrollment**, and sometimes more than one (re-registrations, batch files). Each portal has its own columns, ID format and omissions:

**School Portal**
`Student ID` (`SCH-` + 6 digits), `Student Name`, `Gender (M/F)`, `DOB` (dd/mm/yyyy), `Class`, `School Name`, `Father/Guardian Name`, `Village`, `District`, `Guardian Mobile`, `Attendance %`, `Annual Grade`. **No email, no own phone, no Aadhaar.**

**Skills Portal**
`Candidate ID` (`SKL` + 5 digits, no dash), `Full Name`, `Sex`, `Date of Birth` (mix of `yyyy-mm-dd` and `dd-mm-yy`), `Mobile`, `Email`, `Qualification`, `Course`, `Batch`, `Certified (Y/N)`, `Score`, `Address` (free text including village/district), `Aadhaar` (sometimes present). **No guardian name for adults, but present for under-18s.**

**Hiring Portal**
`Applicant Ref` (`IH-` + year + `-` + 4 digits), `Name`, `Age` (**no DOB**), `Gender`, `Phone 1`, `Phone 2`, `Email`, `Highest Education`, `Employer`, `Designation`, `Salary Band`, `Date of Joining`, `City`. **No guardian, no village.**

Each file also gets spreadsheet **messiness**: a title row or two above the header, some blank rows, a few merged cells, trailing totals row, some phones stored as numbers (losing leading zeros, scientific notation), dates in mixed formats, and extra whitespace.

### 12.5 Step 4: inject realistic noise (per source record, probabilistic)
Apply independently per record, with rates configurable (defaults in parentheses):
- **Name variation (35%):** transliteration variant, typo (swap/drop/duplicate a letter), initials instead of full token, token order swap, honorific added, case changes (ALL CAPS), extra spaces, middle name dropped.
- **DOB errors (12%):** day/month swapped, year off by one, wrong day, only year present, or replaced by age.
- **Phone (20% differ across portals):** different number (changed phone), formatting variants (`+91 98450 12345`, `098450-12345`), missing, or typo in one digit.
- **Guardian name variation (25%)** same as names, and sometimes missing.
- **Place spelling variants (25%)** and village omitted.
- **Gender missing (3%)**; **education inconsistent (5%)**.
- **Name change after marriage (about 1.5% of adult women):** surname differs in later portals.
- **Duplicates within a portal (2%):** the same person registered twice in the same portal with slightly different details (these should be caught by within-portal matching).
- **Junk rows (1%):** blank names, test entries, obvious fake phones, to exercise error handling.

### 12.6 Planted edge cases (must exist and be listed in `datagen/out/README.md`)
1. At least **40 sibling pairs** and **15 twin pairs** that must NOT merge.
2. At least **30 groups of unrelated people with identical or near-identical names** in the same district (must not auto-link on name alone).
3. At least **60 people whose phone changed** across portals but name + DOB + guardian still agree.
4. At least **25 people with no overlapping contact fields** across portals, where only name, DOB (or age) and place connect them (should land in the review queue, not auto-link).
5. At least **20 hiring-portal records with age only**, whose matching school/skills record has an exact DOB.
6. At least **15 married-name changes.**
7. At least **100 people who are eligible for the next stage and not yet enrolled.**

### 12.7 Step 5: scanned paper records
Generate with Pillow (`datagen/scans.py`):
- **40 single-person forms** from a template ("Nirmaan Registration Form": Name, DOB, Gender, Father/Guardian, Village, District, Mobile, Education, Program). Use a handwriting-style font if available, otherwise a clean print font, plus noise: random rotation (+/-3 degrees), slight blur, speckle, uneven contrast, a faint shadow edge, and for ~20% heavy degradation.
- **6 register pages** with a 12-15 row table (Sl No, Name, Age/DOB, Guardian, Village, Phone).
- Pull the people from the **same ground-truth population** (so scans link to people who also exist in spreadsheets).
- Write `ocr_ground_truth.json` with the exact expected fields for each image, used by `MockOcrEngine` and by an OCR accuracy test that records field-level accuracy with real Tesseract (do not fail the build on accuracy, only report it).

### 12.8 Step 6: evaluation harness (`datagen/evaluate.py`)
After loading the synthetic data through the real pipeline, compare the system's links against `source_to_person.csv` and report:
- **Pairwise precision, recall and F1** over all record pairs, for (a) auto-links only and (b) auto-links + confirmed review queue.
- **False merges** broken down by trap type (sibling, twin, same-name).
- **Review queue size** and what percentage of queued pairs were true matches.
- **Next-stage suggestions:** precision/recall against the ground-truth "eligible" label.
- Targets for tuning thresholds: **auto-link precision >= 0.99**, **overall recall (auto + review) >= 0.92**, **zero sibling/twin auto-merges**, review queue **< 12%** of records.
- Output a markdown report to `docs/MATCHING_REPORT.md` and use it to tune `matching_config.yaml`.

Add a **small fixture set** (about 200 people) generated with the same code for fast unit tests.

## 13. API surface (indicative)

```
POST /api/auth/login
GET  /api/dashboard/summary | /funnel | /trends | /data-quality | /geo
POST /api/ingest/spreadsheet/preview | /commit
POST /api/ingest/manual
POST /api/ingest/ocr/upload ; GET /api/ocr/documents ; POST /api/ocr/{id}/verify
POST /api/ingest/{portal_code}/records          (API key)
GET  /api/ingestion-jobs ; GET /api/ingestion-jobs/{id}/errors.csv
GET  /api/beneficiaries?q=&filters... ; GET /api/beneficiaries/{id} ; GET .../timeline
POST /api/beneficiaries/{id}/merge ; POST /api/merges/{id}/undo
GET  /api/review-queue ; POST /api/review-queue/{id}/decision
GET  /api/suggestions ; POST /api/suggestions/refresh ; PATCH /api/suggestions/{id}
GET/PUT /api/eligibility-rules ; POST /api/eligibility-rules/test
GET/POST /api/templates ; POST /api/campaigns/preview ; POST /api/campaigns ; GET /api/notifications
GET/PUT /api/settings/matching | /mappings | /programs
GET  /api/audit-log
```
Auto-generate OpenAPI docs. Validate all input with Pydantic.

## 14. Milestones (build in this order)

Each milestone ends with passing tests, a commit and a short note in `docs/PROGRESS.md`.

| # | Milestone | Acceptance criteria |
|---|---|---|
| 0 | Repo scaffold: docker-compose, backend/frontend skeleton, Makefile, CI-style `make test`, seeded admin login | `make dev` runs; login works |
| 1 | **Data generator** (section 12, steps 1-4, plus the fixture set and `README.md` of edge cases) | Generates all spreadsheets and truth files deterministically; counts of planted edge cases meet 12.6 |
| 2 | DB models + migrations + seed programs, portals, rules, templates | Alembic upgrade works on Postgres and SQLite |
| 3 | Normalization library with thorough unit tests (names, phones, dates, places, Aadhaar hashing) | Table-driven tests including every variant in 7; >90% coverage on this module |
| 4 | Spreadsheet ingestion: parser, mapping suggestion, preview, commit, idempotency, error CSV | Synthetic files from all three portals ingest end-to-end |
| 5 | **Matcher**: blocking, scoring, decisions, clustering, merge/unmerge, review queue API | `evaluate.py` runs and meets the targets in 12.8 (tune config until it does) |
| 6 | Eligibility engine + suggestions + refresh job | Suggestions match the ground-truth eligible set within the target |
| 7 | Frontend core: login, beneficiaries list/search, profile with timeline, review queue UI | Can demo a person's cross-portal journey |
| 8 | Ingest UI: spreadsheet wizard, manual form with live duplicate hints | Works against the real API |
| 9 | Synthetic scans (12.7), OCR pipeline, verification screen, MockOcrEngine | Scanned people link to existing masters after verification |
| 10 | Notifications: templates, recipient resolution, campaign preview/send, adapters, dry-run, consent/opt-out/dedupe window | Campaign from suggestions to message log works; skipped reasons shown |
| 11 | **Admin dashboard** with all KPIs, funnel, trends, data quality, geography, activity feed | Numbers reconcile with the DB (add a test comparing dashboard totals to direct queries) |
| 12 | Settings screens (rules editor with test button, thresholds, mappings), audit log viewer | Rule edit changes suggestions on refresh |
| 13 | Hardening: pagination, error states, loading states, README, demo script, final `MATCHING_REPORT.md` | Fresh clone -> `make seed && make dev` yields a working demo |

## 15. Testing requirements

- Unit tests: normalizers, each scoring signal, sibling/twin guards, rule evaluator, template rendering, recipient resolution.
- Property-style tests for matching: shuffling input order must not change final clusters (order independence); re-ingesting the same file must not change anything (idempotency).
- Integration tests: ingest -> match -> suggest -> campaign for the fixture set.
- The `evaluate.py` quality gate must run in `make test-quality` and fail if the section 12.8 targets regress.
- One end-to-end Playwright smoke test: log in, import a spreadsheet, resolve one review item, view a profile timeline, preview a campaign.

## 16. Security and privacy requirements

- Passwords hashed (argon2/bcrypt). JWT or secure-cookie sessions. API keys per portal, hashed at rest.
- Aadhaar: only salted hash + last 4. Raw value never logged or persisted. Mask phone numbers in lists (`98xxxxx345`) with an explicit "reveal" action that is audit-logged.
- All file uploads size-limited and type-checked. Uploaded scans stored outside the web root.
- Every read of a profile, export, merge, unmerge and send is in `audit_log`.
- No real personal data anywhere in the repo. All synthetic data is clearly labeled.
- `.env.example` documents every setting (DB URL, salt, API keys, `DRY_RUN`, provider credentials).

## 17. Demo script (write this into `docs/DEMO.md` and make the seed data support it)

1. Admin logs in and sees the dashboard: totals, portal split, the SA -> SD -> IH funnel and the data-quality panel.
2. Upload a school-portal spreadsheet and a skills-portal spreadsheet. Watch the live progress as people get linked across portals.
3. Open one person who appears in both portals: show the merged profile, the identifiers from each portal, and the timeline.
4. Show the review queue with an ambiguous pair (same name, no phone), the evidence weights, and resolve it.
5. Show a sibling pair that was correctly **not** merged.
6. Upload a scanned paper form, verify the OCR output, and watch it link to an existing person.
7. Open next-stage suggestions with the reasons, select a group, preview a campaign in Hindi, and send in dry-run; show the delivery log and skipped reasons.
8. Return to the dashboard: numbers have updated, and show `MATCHING_REPORT.md` precision/recall.

## 18. Out of scope (do not build)

- Beneficiary-facing login or app.
- Real SMS/WhatsApp integration beyond the adapter interface.
- Multi-role permissions (design for it, do not implement).
- Mobile app / offline sync.
- Payments, document storage beyond scanned registration records.