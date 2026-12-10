# Demo script

All data is synthetic. Prepare once:

```bash
make seed            # fresh DB with 3 of the 5 portal files loaded; 2 are held back for step 2
make dev             # http://127.0.0.1:5173  (admin@nirmaan.local / admin123)
make demo-pointers   # prints the exact records to open in steps 3-6
make demo-kit        # writes demo/ : a small file of new registrations to dedupe, a clean scan to OCR,
                     # a register page, and manual-entry values; every outcome is verified (see demo/README.md)
```

`make demo-pointers` prints links like `/beneficiaries/12`. Open them under the UI's address (http://127.0.0.1:5173).

## 1. Dashboard
Log in. The dashboard shows:
- unique beneficiaries vs source records, with the split per portal
- people in two or more programs
- the **journey Sankey** (School Adoption → Skill Development → Impact Hiring), with drop-offs and "eligible but not enrolled"
- the **data-quality** panel: missing phone, DOB and guardian per portal; invalid phones; how records were linked

## 2. Upload two spreadsheets
On **Ingest → Upload spreadsheet**:
1. Portal **School Adoption**, file `datagen/out/portals/school_portal_2024.csv`.
   - It is a re-export with renamed headers ("Name of Student", "Parent Mobile No."); the mapping is suggested automatically.
   - Check the cleaned preview, then click **Import**. The progress bar moves through normalizing and matching, and the result counts show how many records linked to people who already exist.
2. Portal **Skill Development**, file `datagen/out/portals/skills_portal_batchB.csv`.
   - The saved mapping is applied ("mapping: saved · default").
   - Import it.

## 3. One person across portals
Open the person from `make demo-pointers` (step 3):
- **Linked source records** has one row per portal, each with its own portal ID.
- **Identifiers** lists every phone, email and portal ID, with its source and first/last seen.
- The **journey strip** and **timeline** combine all programs.
- **Reveal contact** is audited (see **Audit log**).

## 4. Review queue
Open **Review queue** (or the link from demo pointers). Pick a pair, for example the same name with no shared phone:
- Fields are colour-coded (match / near / conflict / missing).
- The **evidence** list shows each weight and the total score.

Click **Same person** (it merges, and the merge can be undone from the profile) or **Different people** (remembered; the pair never resurfaces).

## 5. Siblings correctly kept apart
Open the twins or siblings from demo pointers. They share a guardian, phone and village, and (for twins) a date of birth, but they remain separate people. The household guard blocks the link and the review queue never offered it.

## 6. Scanned form → existing person
On **Ingest → Scanned forms (OCR)**:
1. Upload the form named by demo pointers (step 6), for example `datagen/out/scans/forms/form_0003.png`.
2. Open **Verify**. The image is on the left; the extracted fields are on the right, with low-confidence fields highlighted.
3. Correct anything that was misread and choose the program.
4. Click **Approve & import**. The result links to the existing beneficiary (or to the review queue if the evidence is weaker).

Register pages (`datagen/out/scans/registers/*.png`) produce one editable row per person.

## 7. Suggestions → campaign in Hindi (dry run)
1. Open **Suggestions**. Each row says why the person was suggested ("Completed School Adoption in Mar 2023 · Age 18 · Class 10 passed · Not yet in Skill Development").
2. Filter, for example by district, select a group, and click **Message … selected**.
3. Choose template `eligible_next_stage`, channel **SMS**, language **Hindi**.
4. The preview shows 3 rendered messages. Minors are addressed through their guardian. Skip counts show no consent, no contact, opted out, and already messaged within 14 days.
5. Click **Confirm**. Messages send in **dry run**. **Messages & campaigns** shows the delivery log per message and lets you retry failures.
6. The suggestions move to *contacted*, and the person's timeline gains a "contacted" event.

## 8. Back to the dashboard
The numbers have updated:
- more linked people
- messages this month
- the journey flows
- the activity feed lists the imports, merges, OCR verification and campaign

Matching quality is in `docs/MATCHING_REPORT.md`: auto-link precision 0.999, recall 0.97, no sibling or twin merges. Suggestion precision and recall are 0.95 and 0.98 after review.

### Reset
`make seed` rebuilds everything from scratch (deterministic, seed 42).
