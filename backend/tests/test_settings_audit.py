"""Milestone 12: settings and audit log."""


def test_matching_thresholds_roundtrip(client, auth, db):
    from app.matching.config import load_config

    m = client.get("/api/settings/matching", headers=auth).json()
    assert m["thresholds"]["auto"] == 9.0
    r = client.put("/api/settings/matching", headers=auth, json={"thresholds": {"review": 6.0}})
    assert r.status_code == 200 and r.json()["thresholds"]["review"] == 6.0
    assert load_config(db)["thresholds"]["review"] == 6.0
    assert client.put("/api/settings/matching", headers=auth, json={"thresholds": {"review": 10}}).status_code == 422
    assert client.put("/api/settings/matching", headers=auth, json={"weights": {"bogus": 1}}).status_code == 422
    client.delete("/api/settings/matching", headers=auth)
    assert client.get("/api/settings/matching", headers=auth).json()["thresholds"]["review"] == 5.5


def test_programs_portals_and_key_rotation(client, auth):
    s = client.get("/api/settings/programs", headers=auth).json()
    assert {p["code"] for p in s["programs"]} == {"SA", "SD", "IH"}
    key = client.post("/api/settings/portals/SKILLS/rotate-key", headers=auth).json()["api_key"]
    row = {"portal_record_id": "SKL-9", "full_name": "Test Person", "dob": "01/01/2000"}
    assert client.post("/api/ingest/SKILLS/records", headers={"X-API-Key": key}, json=[row]).status_code == 200
    assert client.post("/api/ingest/SKILLS/records", headers={"X-API-Key": "dev-skills-key"}, json=[row]).status_code == 401


def test_audit_log_filters(client, auth):
    client.post("/api/settings/portals/SCHOOL/rotate-key", headers=auth)
    a = client.get("/api/audit-log", headers=auth, params={"action": "rotate_api_key"}).json()
    assert a["total"] == 1 and a["items"][0]["user"] == "admin@nirmaan.local"
    assert "rotate_api_key" in a["actions"]
    assert "api_key" not in str(a["items"][0]["detail"] or "")
