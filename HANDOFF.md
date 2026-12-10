# Handoff — final state

Everything needed to run the demo is in this repo, including the data.

## Included data (all synthetic)
- `backend/nirmaan.db` — ready-to-use SQLite database: 2,306 people, 739 match suggestions,
  role users, projects and assignments already loaded. No seeding needed.
- `backend/storage/` — the uploaded spreadsheet and OCR files the database refers to.
- `datagen/out/` — the generated source data: portal CSV/XLSX exports, scanned forms and
  registers (for OCR), and the ground-truth files used for the matching report.
- `demo/` — the demo kit: a register to OCR and records that will be deduplicated
  (see `docs/DEMO.md`).

## Slides
`presentation/Nirmaan_One.pptx` (PDF copy alongside): 12 slides with speaker notes on every slide.

## Run it
```bash
make install   # once
make dev       # API on http://127.0.0.1:8000, UI on http://127.0.0.1:5173
```
Local logins are listed in `README_LOCAL_TESTING.md` (section 4).
To rebuild the database from scratch instead: delete `backend/nirmaan.db` and run `make seed`.

## Live Azure deployment
https://nirmaan-one.blackwave-f731c660.uaenorth.azurecontainerapps.io — see `docs/DEPLOY.md`.
The live passwords are not in git; ask Manas for them. The app sleeps when idle, so open it a
minute before presenting.
