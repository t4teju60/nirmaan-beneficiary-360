"""Print concrete examples in the seeded database for each step of docs/DEMO.md (synthetic data only).

Usage: make demo-pointers   (or: cd backend && python -m datagen.demo_pointers from the repo root)
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main(out: Path = ROOT / "datagen" / "out") -> None:
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Beneficiary, MatchCandidate, Portal, SourceRecord

    db = SessionLocal()
    persons = {r["person_id"]: r for r in csv.DictReader(open(out / "truth" / "persons.csv"))}
    truth = {(r["portal"], r["portal_record_id"]): r["person_id"] for r in csv.DictReader(open(out / "truth" / "source_to_person.csv"))}
    pc = {p.id: p.code for p in db.scalars(select(Portal))}
    masters_of: dict[str, set[int]] = defaultdict(set)
    portals_of: dict[int, set[str]] = defaultdict(set)
    for r in db.scalars(select(SourceRecord)):
        pid = truth.get((pc[r.portal_id], r.portal_record_id))
        if pid:
            masters_of[pid].add(r.master_id)
        portals_of[r.master_id].add(pc[r.portal_id])

    print("Demo pointers (SYNTHETIC data). Open http://127.0.0.1:5173 and log in as admin@nirmaan.local\n")

    # 3. a person linked across portals
    multi = sorted((m for m, ps in portals_of.items() if len(ps) >= 3), key=lambda m: m)[:1] or \
        sorted((m for m, ps in portals_of.items() if len(ps) >= 2))[:1]
    for m in multi:
        b = db.get(Beneficiary, m)
        print(f"Step 3  person in {len(portals_of[m])} portals: {b.full_name} -> /beneficiaries/{b.id} ({b.nirmaan_id})")

    # 4. an ambiguous review pair
    c = db.scalars(select(MatchCandidate).where(MatchCandidate.status == "pending").order_by(MatchCandidate.score)).first()
    if c:
        print(f"Step 4  review pair: /review?focus={c.id} (score {c.score:.1f})")

    # 5. siblings / twins kept apart
    hh: dict[str, list[str]] = defaultdict(list)
    for pid, p in persons.items():
        if p["household_id"]:
            hh[p["household_id"]].append(pid)
    shown = 0
    for pid, p in persons.items():
        tw = p.get("twin_of")
        if tw and pid < tw and masters_of.get(pid) and masters_of.get(tw) and not masters_of[pid] & masters_of[tw]:
            a, b = db.get(Beneficiary, min(masters_of[pid])), db.get(Beneficiary, min(masters_of[tw]))
            print(f"Step 5  twins kept apart: {a.full_name} (/beneficiaries/{a.id}) vs {b.full_name} (/beneficiaries/{b.id}); "
                  f"same guardian {p['guardian_name']}, same DOB {p['dob']}")
            shown += 1
            break
    for members in hh.values():
        if shown >= 2:
            break
        ms = [m for m in members if masters_of.get(m) and not persons[m].get("twin_of")]
        if len(ms) >= 2 and not masters_of[ms[0]] & masters_of[ms[1]]:
            a, b = db.get(Beneficiary, min(masters_of[ms[0]])), db.get(Beneficiary, min(masters_of[ms[1]]))
            print(f"Step 5  siblings kept apart: {a.full_name} (/beneficiaries/{a.id}) vs {b.full_name} (/beneficiaries/{b.id}); "
                  f"same guardian {persons[ms[0]]['guardian_name']}")
            shown += 1

    # 6. a scanned form whose person already exists
    gt = out / "scans" / "ocr_ground_truth.json"
    if gt.exists():
        for name, t in json.loads(gt.read_text())["images"].items():
            r = t["records"][0]
            if t["layout"] == "form" and not t["handwriting_font"] and masters_of.get(r["person_id"]):
                m = min(masters_of[r["person_id"]])
                print(f"Step 6  upload datagen/out/scans/{name} ({r['full_name']}); it should link to /beneficiaries/{m}")
                break
    print("Step 2  upload datagen/out/portals/school_portal_2024.csv (School portal) and skills_portal_batchB.csv (Skills portal)")
    db.close()


if __name__ == "__main__":
    main()
