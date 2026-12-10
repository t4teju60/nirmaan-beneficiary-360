"""Milestone 4: spreadsheet ingestion end to end."""
import io
import json

from sqlalchemy import func, select

from app.ingest.spreadsheet import parse_table, suggest_mapping
from app.models import Beneficiary, IngestionJob, SourceRecord
from app.worker import run_pending

FILES = ["school_portal_2022.xlsx", "school_portal_2024.csv", "skills_portal_batchA.xlsx",
         "skills_portal_batchB.csv", "hiring_portal_2025.xlsx"]


def test_parser_handles_messy_files(fixture_data):
    for f in FILES:
        t = parse_table((fixture_data / "portals" / f).read_bytes(), f)
        assert t["header_row"] > 1, "title rows above the header are skipped"
        assert any(s["reason"] == "totals_row" for s in t["skipped"]) or f.endswith("csv")
        assert all(r.get(t["headers"][0]) for r in t["rows"]), "every data row has an ID"
        assert not any(str(r.get(t["headers"][0])).lower().startswith("total") for r in t["rows"])


def test_merged_cells_are_filled(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Some title"])
    ws.append([])
    ws.append(["Student ID", "Student Name", "District"])
    ws.append(["SCH-000001", "Ravi", "Mandya"])
    ws.append(["SCH-000002", "Kavya", None])
    ws.merge_cells("C4:C5")
    ws.append(["Total", 2])
    buf = io.BytesIO()
    wb.save(buf)
    t = parse_table(buf.getvalue(), "x.xlsx")
    assert [r["District"] for r in t["rows"]] == ["Mandya", "Mandya"]
    assert len(t["rows"]) == 2


def test_mapping_suggestions_match_expected(fixture_data):
    expected = json.loads((fixture_data / "config" / "column_mappings.json").read_text())
    for f in FILES:
        t = parse_table((fixture_data / "portals" / f).read_bytes(), f)
        got = {h: v for h, v in suggest_mapping(t["headers"]).items() if v}
        assert got == expected[f]["mapping"], f


def _upload(client, auth, path, portal):
    with open(path, "rb") as fh:
        r = client.post("/api/ingest/spreadsheet/preview", headers=auth,
                        data={"portal_code": portal}, files={"file": (path.name, fh)})
    assert r.status_code == 200, r.text
    return r.json()


def test_preview_commit_idempotent_and_errors(client, auth, db, fixture_data):
    path = fixture_data / "portals" / "school_portal_2022.xlsx"
    pv = _upload(client, auth, path, "SCHOOL")
    assert len(pv["preview"]) == 20 and pv["totals"]["rows"] > 20
    assert pv["mapping"]["Student Name"] == "full_name"
    assert any(p["errors"] or p["warnings"] for p in pv["preview"]) or pv["totals"]["with_warnings"] > 0
    r = client.post("/api/ingest/spreadsheet/commit", headers=auth, json={
        "upload_token": pv["upload_token"], "portal_code": "SCHOOL", "mapping": pv["mapping"],
        "filename": path.name, "save_mapping_name": "school-2022"})
    assert r.status_code == 200, r.text
    job_id = r.json()["job_id"]
    run_pending()
    job = client.get(f"/api/ingestion-jobs/{job_id}", headers=auth).json()
    assert job["status"] == "done", job
    st = job["stats"]
    assert st["rows_read"] == pv["totals"]["rows"]
    assert st["normalized"] + st["errors"] + st["duplicates_skipped"] == st["rows_read"]
    assert st["new_master"] > 0 and st["errors"] >= 1  # junk rows are rejected
    n_rec = db.scalar(select(func.count(SourceRecord.id)))
    n_ben = db.scalar(select(func.count(Beneficiary.id)))
    assert n_rec == st["normalized"]

    csv_text = client.get(f"/api/ingestion-jobs/{job_id}/errors.csv", headers=auth).text
    assert csv_text.splitlines()[0].startswith("row,portal_record_id,errors")
    assert len(csv_text.splitlines()) == st["errors"] + 1

    # re-uploading the same file is a no-op; the saved mapping is picked automatically
    pv2 = _upload(client, auth, path, "SCHOOL")
    assert pv2["mapping_source"].startswith("saved:")
    r = client.post("/api/ingest/spreadsheet/commit", headers=auth, json={
        "upload_token": pv2["upload_token"], "portal_code": "SCHOOL", "mapping": pv2["mapping"], "filename": path.name})
    run_pending()
    st2 = client.get(f"/api/ingestion-jobs/{r.json()['job_id']}", headers=auth).json()["stats"]
    assert st2["normalized"] == 0 and st2["duplicates_skipped"] == st["normalized"]
    db.expire_all()
    assert db.scalar(select(func.count(SourceRecord.id))) == n_rec
    assert db.scalar(select(func.count(Beneficiary.id))) == n_ben


def test_all_portal_files_ingest_and_aadhaar_never_stored(client, auth, db, fixture_data):
    for f, portal in [("school_portal_2022.xlsx", "SCHOOL"), ("skills_portal_batchA.xlsx", "SKILLS"),
                      ("hiring_portal_2025.xlsx", "HIRING"), ("school_portal_2024.csv", "SCHOOL"),
                      ("skills_portal_batchB.csv", "SKILLS")]:
        pv = _upload(client, auth, fixture_data / "portals" / f, portal)
        r = client.post("/api/ingest/spreadsheet/commit", headers=auth, json={
            "upload_token": pv["upload_token"], "portal_code": portal, "mapping": pv["mapping"], "filename": f})
        assert r.status_code == 200
    run_pending()
    jobs = db.scalars(select(IngestionJob)).all()
    assert all(j.status == "done" for j in jobs)
    linked = db.scalar(select(func.count(SourceRecord.id)).where(SourceRecord.match_status == "auto_linked"))
    assert linked > 0, "records from different portals were linked"
    import csv

    persons = list(csv.DictReader(open(fixture_data / "truth" / "persons.csv")))
    raw_aadhaar = {p["aadhaar_synthetic"] for p in persons if p["aadhaar_synthetic"]}
    for r in db.scalars(select(SourceRecord)):
        blob = json.dumps(r.raw_json) + json.dumps(r.normalized_json)
        assert not any(a in blob for a in raw_aadhaar)


def test_bad_upload_rejected(client, auth):
    r = client.post("/api/ingest/spreadsheet/preview", headers=auth, data={"portal_code": "SCHOOL"},
                    files={"file": ("evil.exe", b"MZ...")})
    assert r.status_code == 415


def test_api_push(client, db):
    rows = [{"Candidate ID": "SKL12345", "Full Name": "Ravi Kumar", "Date of Birth": "2004-05-06", "Mobile": "9845012345",
             "Sex": "Male"}, {"portal_record_id": "SKL12346", "full_name": "TEST"}]
    r = client.post("/api/ingest/SKILLS/records", json=rows, headers={"X-API-Key": "wrong"})
    assert r.status_code == 401
    r = client.post("/api/ingest/SKILLS/records", json=rows, headers={"X-API-Key": "dev-skills-key"})
    assert r.status_code == 200, r.text
    assert r.json()["stats"]["normalized"] == 1 and r.json()["stats"]["errors"] == 1
    r2 = client.post("/api/ingest/SKILLS/records", json=rows, headers={"X-API-Key": "dev-skills-key"})
    assert r2.json()["stats"]["duplicates_skipped"] == 1


def test_manual_entry_with_live_duplicate_hint(client, auth):
    base = {"full_name": "Kavya R", "dob": "05/03/2008", "guardian_name": "Ramappa", "guardian_phone": "9845011111",
            "village": "Maddur", "district": "Mandya", "gender": "F"}
    r = client.post("/api/ingest/manual", headers=auth, json={"portal_code": "SCHOOL", "fields": base})
    assert r.status_code == 200, r.text
    first = r.json()["beneficiary_id"]
    r = client.post("/api/ingest/manual/check", headers=auth,
                    json={"portal_code": "SKILLS", "fields": {"full_name": "Kavya", "dob": "2008-03-05"}})
    hits = r.json()["matches"]
    assert hits and hits[0]["beneficiary_id"] == first
    r = client.post("/api/ingest/manual", headers=auth, json={"portal_code": "SCHOOL", "fields": {"full_name": ""}})
    assert r.status_code == 422


def test_direct_entry_without_a_program(client, auth):
    """A person who is in no portal can be added directly; a later portal record links to them."""
    person = {"full_name": "Shruthi Hegde", "dob": "11/07/2006", "phone": "9845022222", "village": "Sirsi",
              "district": "Uttara Kannada", "state": "KA", "gender": "Female", "guardian_name": "Ganapati Hegde"}
    r = client.post("/api/ingest/manual", headers=auth, json={"portal_code": "DIRECT", "fields": person})
    assert r.status_code == 200, r.text
    bid = r.json()["beneficiary_id"]
    assert r.json()["match_status"] == "new_master"
    prof = client.get(f"/api/beneficiaries/{bid}", headers=auth).json()
    assert prof["full_name"] == "Shruthi Hegde" and prof["enrollments"] == []
    assert prof["state"] == "Karnataka"
    later = {**person, "portal_record_id": "SKL40001", "full_name": "Shruti Hegde", "phone": "+91 98450 22222"}
    r = client.post("/api/ingest/manual", headers=auth, json={"portal_code": "SKILLS", "fields": later})
    assert r.json()["match_status"] == "auto_linked" and r.json()["beneficiary_id"] == bid
