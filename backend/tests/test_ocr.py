"""Milestone 9: OCR pipeline with MockOcrEngine, verification, linking; extraction unit tests."""
import io
import json

import pytest
from PIL import Image
from sqlalchemy import select

from app.models import SourceRecord
from app.ocr.extract import extract, group_lines, to_canonical
from app.worker import run_pending


@pytest.fixture(scope="session")
def scans(fixture_data):
    from datagen.scans import generate_scans

    generate_scans(fixture_data, seed=42, n_forms=3, n_registers=1)
    return fixture_data / "scans"


@pytest.fixture
def mock_truth(scans, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("OCR_ENGINE", "mock")
    monkeypatch.setenv("OCR_GROUND_TRUTH_PATH", str(scans / "ocr_ground_truth.json"))
    get_settings.cache_clear()
    yield json.loads((scans / "ocr_ground_truth.json").read_text())["images"]
    get_settings.cache_clear()


def _w(text, left, top):
    return {"text": text, "conf": 90.0, "left": left, "top": top, "width": 15 * len(text), "height": 30}


def test_form_extraction_by_labels():
    words = [_w("Full", 90, 300), _w("Name:", 160, 300), _w("Kavya", 480, 302), _w("Gowda", 590, 298),
             _w("Date", 90, 400), _w("of", 160, 400), _w("Birth:", 200, 400), _w("05103/2009", 480, 400),
             _w("Mobile:", 90, 500), _w("98450", 480, 500), _w("1I111", 580, 500), _w("~~", 700, 500)]
    ex = extract(words)
    r = ex["records"][0]
    assert ex["layout"] == "form"
    assert r["full_name"] == "Kavya Gowda" and r["dob"] == "05/03/2009" and r["phone"] == "9845011111"
    assert ex["confidences"][0]["village"] == 0.0


def test_register_extraction_and_age_column():
    words = [_w("Program:", 70, 185), _w("Skill", 200, 185), _w("Development", 280, 185), _w("District:", 700, 185), _w("Mandya", 850, 185)]
    words += [_w(h, x, 300) for h, x in [("Sl", 60), ("No", 100), ("Name", 145), ("Age/DOB", 435), ("Guardian", 610), ("Village", 870), ("Phone", 1040)]]
    for i, (n, a, g, v, p) in enumerate([("Ravi", "17", "Ramappa", "Maddur", "9845022222"), ("Asha", "01/02/2004", "Kempaiah", "Malavalli", "9845033333")]):
        y = 380 + i * 82
        words += [_w(str(i + 1), 60, y), _w(n, 145, y), _w(a, 435, y), _w(g, 610, y), _w(v, 870, y), _w(p, 1040, y)]
    ex = extract(words)
    assert ex["layout"] == "register" and len(ex["records"]) == 2
    assert ex["meta"] == {"program": "SD", "district": "Mandya"}
    assert ex["records"][1]["guardian_name"] == "Kempaiah"
    assert to_canonical(ex["records"][0])["age"] == "17"


def test_group_lines_tolerates_jitter():
    lines = group_lines([_w("a", 10, 100), _w("b", 50, 106), _w("c", 10, 200)])
    assert [[w["text"] for w in ln] for ln in lines] == [["a", "b"], ["c"]]


def _upload(client, auth, path):
    return client.post("/api/ingest/ocr/upload", headers=auth, files=[("files", (path.name, path.read_bytes(), "image/png"))])


def test_scan_links_to_existing_person_after_verification(db, client, auth, scans, mock_truth, fixture_data):
    from app.ingest.loader import load_directory

    load_directory(db, fixture_data)
    name, t = next((k, v) for k, v in mock_truth.items() if v["layout"] == "form" and t_in(v))
    r = _upload(client, auth, scans / name)
    assert r.status_code == 200
    run_pending()
    docs = client.get("/api/ocr/documents", headers=auth, params={"status": "pending_review"}).json()
    assert docs["total"] == 1
    d = client.get(f"/api/ocr/documents/{docs['items'][0]['id']}", headers=auth).json()
    exp = t["records"][0]
    assert d["extracted"][0]["full_name"] == exp["full_name"] and d["extracted"][0]["phone"] == exp["phone"]
    assert d["suggested_portal"] == t["portal"]
    # nothing is created before verification
    assert db.scalars(select(SourceRecord).where(SourceRecord.portal_record_id.like("SCAN-%"))).first() is None
    img = client.get(f"/api/ocr/documents/{d['id']}/image", headers=auth)
    assert img.status_code == 200 and img.content.startswith(b"\x89PNG")
    res = client.post(f"/api/ocr/{d['id']}/verify", headers=auth, json={"action": "approve", "records": d["extracted"]}).json()
    assert res["status"] == "verified"
    link = res["linked"][0]
    assert link["match_status"] in ("auto_linked", "pending_review")
    prof = client.get(f"/api/beneficiaries/{link['beneficiary_id']}", headers=auth).json()
    portals = {s["portal"] for s in prof["source_records"]}
    if link["match_status"] == "auto_linked":
        assert len(prof["source_records"]) >= 2 and portals & set(exp["in_portals"])
    rec = db.scalars(select(SourceRecord).where(SourceRecord.portal_record_id.like("SCAN-%"))).one()
    assert rec.source_mode == "ocr"
    assert client.post(f"/api/ocr/{d['id']}/verify", headers=auth, json={"action": "approve", "records": d["extracted"]}).status_code == 409


def t_in(v):
    return bool(v["records"][0]["in_portals"])


def test_register_and_reject(db, client, auth, scans, mock_truth):
    name = next(k for k, v in mock_truth.items() if v["layout"] == "register")
    _upload(client, auth, scans / name)
    run_pending()
    d = client.get("/api/ocr/documents", headers=auth).json()["items"][0]
    assert d["layout"] == "register" and d["records"] == len(mock_truth[name]["records"])
    assert client.post(f"/api/ocr/{d['id']}/verify", headers=auth, json={"action": "reject"}).json()["status"] == "rejected"


def test_upload_validation(client, auth):
    bad = client.post("/api/ingest/ocr/upload", headers=auth, files=[("files", ("x.exe", b"MZ", "application/octet-stream"))])
    assert bad.status_code == 415
    fake = client.post("/api/ingest/ocr/upload", headers=auth, files=[("files", ("x.png", b"not a png", "image/png"))])
    assert fake.status_code == 415
    buf = io.BytesIO()
    Image.new("L", (50, 50), 255).save(buf, "PNG")
    ok = client.post("/api/ingest/ocr/upload", headers=auth, files=[("files", ("blank.png", buf.getvalue(), "image/png"))])
    assert ok.status_code == 200
