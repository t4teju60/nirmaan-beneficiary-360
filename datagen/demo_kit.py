"""Build a small, verified demo kit in demo/ (SYNTHETIC data only).

It picks people who already exist in the seeded database and writes:
  demo/1_new_skills_registrations.csv  rows designed to show each dedup outcome
  demo/2_scanned_form.png              a clean printed registration form of an existing person
  demo/3_scanned_register.png          a printed register page (one row per person)
  demo/README.md                       what to do with each file and what should happen

Every outcome is checked by loading the kit into a temporary copy of the database; the real one is untouched.
Run after `make seed`:  make demo-kit
"""
from __future__ import annotations

import csv
import random
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))
OUT = ROOT / "demo"
HEADERS = ["Candidate ID", "Full Name", "Sex", "Date of Birth", "Mobile", "Email", "Qualification", "Course", "Batch",
           "Certified (Y/N)", "Score", "Address", "Aadhaar", "Guardian Name", "Batch Start", "Batch End", "Status"]
SEX = {"F": "Female", "M": "Male"}


def _fmt_phone(p: str) -> str:
    return f"+91 {p[:5]}-{p[5:]}"


def _respell(name: str) -> str:
    """A plausible re-spelling, the kind data-entry staff produce."""
    swaps = [("aa", "a"), ("ee", "i"), ("th", "t"), ("sh", "s"), ("v", "w"), ("i", "ee"), ("u", "oo"), ("a", "aa")]
    toks = name.split()
    first = toks[0]
    for a, b in swaps:
        if a in first[1:]:
            toks[0] = first[0] + first[1:].replace(a, b, 1)
            break
    return " ".join(toks)


def _row(cid, name, sex, dob, mobile, village, district, guardian, course="Retail Sales", status="Active",
         email="", qual="SSLC"):
    return {"Candidate ID": cid, "Full Name": name, "Sex": sex, "Date of Birth": dob, "Mobile": mobile, "Email": email,
            "Qualification": qual, "Course": course, "Batch": "RET-2025-D01", "Certified (Y/N)": "N", "Score": "",
            "Address": f"#12, Main Road, {village}, {district}" if village else district or "", "Aadhaar": "",
            "Guardian Name": guardian or "", "Batch Start": "02/06/2025", "Batch End": "", "Status": status}


def pick_people(db):
    from sqlalchemy import select

    from app.models import Beneficiary, Portal, SourceRecord
    from app.normalize.dates import age_on

    pc = {p.id: p.code for p in db.scalars(select(Portal))}
    portals: dict[int, set] = {}
    for r in db.scalars(select(SourceRecord)):
        portals.setdefault(r.master_id, set()).add(pc[r.portal_id])
    ref = date(2025, 6, 30)
    good = []
    for b in db.scalars(select(Beneficiary).where(Beneficiary.status == "active").order_by(Beneficiary.id)):
        if (b.dob_precision == "exact" and b.dob and 16 <= age_on(b.dob, ref) <= 24 and (b.primary_phone or b.guardian_phone)
                and b.guardian_name and b.village and b.district and b.gender in ("F", "M") and len(b.full_name.split()) >= 2):
            good.append((b, portals.get(b.id, set())))
    school_only = [b for b, p in good if p == {"SCHOOL"}]
    skills = [b for b, p in good if "SKILLS" in p]
    return school_only, skills


def build_rows(school_only, skills, rng):
    rows, expect = [], []
    sa = iter(school_only)

    def phone(b):
        return b.primary_phone or b.guardian_phone

    # 1. school graduate joins skilling: same details, phone formatted differently -> auto-link across portals
    b = next(sa)
    rows.append(_row("SKL-D1001", b.full_name, SEX[b.gender], b.dob.strftime("%d/%m/%Y"), _fmt_phone(phone(b)), b.village, b.district, b.guardian_name))
    expect.append(("auto_linked", b, "School graduate joins skilling (phone written as +91 xxxxx-xxxxx)"))
    # 2. re-spelled name + DOB written month-first style (day/month swapped) -> auto-link
    b = next(sa)
    while b.dob.day > 12 or b.dob.day == b.dob.month:
        b = next(sa)
    rows.append(_row("SKL-D1002", _respell(b.full_name), SEX[b.gender], b.dob.strftime("%m/%d/%Y"), phone(b), b.village, b.district, b.guardian_name))
    expect.append(("auto_linked", b, "Name re-spelled and day/month swapped in the date of birth"))
    # 3. initials + honorific, no phone, but DOB + guardian + village agree -> auto-link
    b = next(sa)
    toks = b.full_name.split()
    alt = f"{'Kum.' if b.gender == 'F' else 'Mr.'} {toks[0]} {toks[-1][0]}"
    rows.append(_row("SKL-D1003", alt, SEX[b.gender], b.dob.strftime("%d-%m-%Y"), "", b.village, b.district, b.guardian_name))
    expect.append(("auto_linked", b, "Honorific + surname shortened to an initial, no phone; DOB, guardian and village agree"))
    # 4. duplicate registration inside the skills portal (new candidate ID) -> auto-link within portal
    s = skills[len(skills) // 3]
    rows.append(_row("SKL-D1004", s.full_name.upper(), SEX[s.gender], s.dob.strftime("%Y-%m-%d"), phone(s), s.village, s.district, s.guardian_name))
    expect.append(("auto_linked", s, "Registered twice in the skills portal under a new candidate ID"))
    # 5. ambiguous: same name + birth year, different phone, no guardian, other district -> review queue
    b = next(sa)
    rows.append(_row("SKL-D1005", b.full_name, SEX[b.gender], str(b.dob.year), "9" + str(rng.randint(100000000, 999999999)), "", b.district, ""))
    expect.append(("pending_review", b, "Same name and birth year only, new phone, no guardian: needs a human"))
    # 6. twin of an existing person: same guardian, phone, DOB, village; different first name -> new person
    b = next(sa)
    twin_first = {"F": ["Divya", "Pooja", "Lakshmi", "Bhavana"], "M": ["Kiran", "Manoj", "Suresh", "Prakash"]}[b.gender]
    first = next(n for n in twin_first if n.lower() not in b.full_name.lower())
    surname = " ".join(b.full_name.split()[1:])
    rows.append(_row("SKL-D1006", f"{first} {surname}", SEX[b.gender], b.dob.strftime("%d/%m/%Y"), phone(b), b.village, b.district, b.guardian_name))
    expect.append(("new_master", b, f"Twin of {b.full_name}: same guardian, phone, birthday and village, different person"))
    # 7-8. brand-new people
    rows.append(_row("SKL-D1007", "Nandini Hosamani", "Female", "14/02/2006", "9481234507", "Hirekerur", "Haveri", "Basavaraj Hosamani"))
    expect.append(("new_master", None, "New person"))
    rows.append(_row("SKL-D1008", "Faizan Mulla", "Male", "03/11/2005", "9740011223", "Jamkhandi", "Bagalkote", "Ibrahim Mulla"))
    expect.append(("new_master", None, "New person"))
    # 9. same new person twice in this very file (different ID, phone formatted) -> linked inside the batch
    rows.append(_row("SKL-D1009", "Nandhini Hosamani", "Female", "14-02-2006", "+91 94812 34507", "Hirekerur", "Haveri", "Basavaraj"))
    expect.append(("auto_linked", None, "Same new person entered twice in this file (Nandini / Nandhini)"))
    return rows, expect


def verify(db_path: Path, csv_path: Path, expect) -> list[tuple]:
    """Load the kit into a throwaway copy of the database and report each row's outcome."""
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    from app.ingest.loader import load_file
    from app.models import SourceRecord

    tmp = Path(tempfile.mkdtemp()) / "kit.db"
    shutil.copy(db_path, tmp)
    eng = create_engine(f"sqlite:///{tmp}")
    s = sessionmaker(bind=eng)()
    load_file(s, csv_path, "SKILLS")
    got = []
    for (want, b, why), cid in zip(expect, [f"SKL-D10{i:02d}" for i in range(1, 10)]):
        r = s.scalars(select(SourceRecord).where(SourceRecord.portal_record_id == cid)).one()
        linked_to_expected = b is None or r.master_id == b.id or want != "auto_linked"
        got.append((cid, want, r.match_status, r.master_id, linked_to_expected, why, b.id if b is not None else None))
    s.close()
    eng.dispose()
    return got


def make_form(person, out: Path):
    from datagen.scans import degrade, render_form

    rng = random.Random(7)
    fields = {"full_name": person.full_name, "dob": person.dob.strftime("%d/%m/%Y"), "gender": SEX[person.gender],
              "guardian_name": person.guardian_name, "village": person.village, "district": person.district,
              "phone": person.primary_phone or person.guardian_phone, "education": person.education_level or "Class 10"}
    img = degrade(render_form(fields, "SA", "NRF-DEMO-0001", rng, hand=False), rng, heavy=False)
    img.save(out)
    return fields


def ocr_check(path: Path) -> dict:
    from PIL import Image

    from app.ocr.engines import TesseractEngine, tesseract_available
    from app.ocr.extract import extract
    from app.ocr.preprocess import preprocess

    if not tesseract_available():
        return {}
    img, info = preprocess(Image.open(path))
    return extract(TesseractEngine().extract(img)["words"], "auto", info["h_lines"])["records"][0]


def main() -> None:
    from sqlalchemy import select

    from app.config import get_settings
    from app.db import SessionLocal
    from app.matching.engine import preview_matches
    from app.models import Beneficiary
    from app.normalize.record import normalize_record

    db_url = get_settings().database_url
    db_path = Path(db_url.replace("sqlite:///", ""))
    OUT.mkdir(exist_ok=True)
    db = SessionLocal()
    school_only, skills = pick_people(db)
    rng = random.Random(42)
    rows, expect = build_rows(school_only, skills, rng)
    csv_path = OUT / "1_new_skills_registrations.csv"
    with open(csv_path, "w", newline="") as f:
        f.write("Skills Portal Candidate Export (Demo batch D) - SYNTHETIC DATA,,,,,,,,,,,,,,,,\n")
        w = csv.DictWriter(f, fieldnames=HEADERS)
        w.writeheader()
        w.writerows(rows)

    # scanned form: an existing person not used above
    used = {b.id for _, b, _ in expect if b is not None}
    candidates = [b for b in school_only if b.id not in used][10:]
    form_person, form_fields, ocr = None, None, {}
    for cand in candidates[:15]:
        p = OUT / "2_scanned_form.png"
        form_fields = make_form(cand, p)
        ocr = ocr_check(p)
        if ocr and all(str(ocr.get(k, "")).replace(" ", "").lower() == str(v).replace(" ", "").lower()
                          for k, v in form_fields.items() if k in ("full_name", "dob", "phone")):
            form_person = cand
            break
    form_link = None
    if form_person:
        from app.ocr.extract import to_canonical

        fn = normalize_record({**to_canonical(ocr or form_fields), "portal_record_id": "X"}, "SA")["normalized"]
        fn["portal_record_id"] = None
        m = preview_matches(db, fn, "SCHOOL")
        form_link = m[0] if m else None
    shutil.copy(ROOT / "datagen" / "out" / "scans" / "registers" / "register_02.png", OUT / "3_scanned_register.png")

    # manual entry person: someone in the hiring portal
    hp = db.scalars(select(Beneficiary).where(Beneficiary.status == "active", Beneficiary.primary_phone.is_not(None),
                                              Beneficiary.dob_precision == "exact").order_by(Beneficiary.id.desc())).first()
    n = normalize_record({"portal_record_id": "X", "full_name": hp.full_name, "dob": hp.dob.strftime("%d/%m/%Y"),
                          "phone": hp.primary_phone}, "SA")["normalized"]
    n["portal_record_id"] = None
    hint = preview_matches(db, n, "SCHOOL")
    db.close()

    results = verify(db_path, csv_path, expect)
    ok = all(r[1] == r[2] and r[4] for r in results)
    readme = render_readme(results, form_person, form_fields, ocr, hp, hint, form_link)
    ok = ok and form_person is not None and form_link is not None and form_link["beneficiary_id"] == form_person.id
    (OUT / "README.md").write_text(readme)
    print(readme)
    print("ALL ROWS BEHAVE AS DESCRIBED" if ok else "WARNING: some rows did not behave as described (see table)")


def render_readme(results, fp, ff, ocr, hp, hint, form_link=None) -> str:
    L = ["# Demo kit (SYNTHETIC data)", "",
         "Generated by `make demo-kit` from the seeded database; outcomes below were verified by loading this kit into a",
         "temporary copy of the database. Regenerate after every `make seed`.", "",
         "## 1. Upload new registrations: `1_new_skills_registrations.csv`", "",
         "**Ingest -> Upload spreadsheet**, portal **Skill Development** -> Read file -> Import.", "",
         "| Row | What it is | Expected | Verified | Show this profile |", "|---|---|---|---|---|"]
    label = {"auto_linked": "linked automatically", "pending_review": "sent to review queue", "new_master": "new person"}
    for cid, want, got, mid, linked_ok, why, existing in results:
        mark = "yes" if want == got and linked_ok else f"NO (got {got})"
        if want == "auto_linked" and existing:
            show = f"/beneficiaries/{existing}"
        elif existing:
            show = f"compare with /beneficiaries/{existing}"
        else:
            show = "search the name in Beneficiaries"
        L.append(f"| {cid} | {why} | {label[want]} | {mark} | {show} |")
    L += ["", "Prefix the profile paths with http://127.0.0.1:5173. After the import, the import summary shows about",
          "5 linked, 1 to review, 3 new. Open the linked profiles to show the new Skills record and identifiers next to",
          "the School record; open **Review queue** for SKL-D1005; search the twin's name (SKL-D1006) and compare it",
          "with the person it resembles: same guardian, phone and birthday, kept apart.", ""]
    if fp:
        L += ["## 2. Scan a paper form: `2_scanned_form.png`", "",
              "**Ingest -> Scanned forms (OCR)** -> upload -> **Verify** -> check fields -> program School Adoption ->",
              f"**Approve & import**. It should link to **{fp.full_name}** -> /beneficiaries/{fp.id}"
              + (f" (verified: matcher score {form_link['score']:.1f}, {form_link['decision']})." if form_link else "."), "",
              "Expected fields: " + ", ".join(f"{k}: {v}" for k, v in ff.items()), ""]
        if ocr:
            L += ["Tesseract read: " + ", ".join(f"{k}: {ocr.get(k, '')}" for k in ff), ""]
    L += ["## 3. Scan a register page: `3_scanned_register.png`", "",
          "Upload with layout **Register page** (or auto). Each row becomes an editable record; untick any you",
          "don't want, choose School Adoption, approve. Most rows link to existing people.", "",
          "## 4. Manual entry with a live duplicate hint", "",
          "**Ingest -> Manual entry**, portal School, and type:", "",
          f"- Full name: `{hp.full_name}`", f"- Date of birth: `{hp.dob.strftime('%d/%m/%Y')}`",
          f"- Mobile: `{hp.primary_phone}`", "",
          "The **Possible existing person** panel shows "
          + (f"{hint[0]['full_name']} ({hint[0]['nirmaan_id']}, score {hint[0]['score']:.1f})" if hint else "the match")
          + " before you save. Try a typo in the name: it still finds them.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    main()
