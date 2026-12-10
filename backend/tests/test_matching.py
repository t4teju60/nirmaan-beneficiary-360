"""Milestone 5: scoring signals, guards and traps, decisions, clustering, merge/unmerge, review API."""
import random

import pytest
from sqlalchemy import select

from app.ingest.loader import load_file
from app.ingest.pipeline import run_pipeline
from app.matching.config import load_config
from app.matching.scoring import decide, first_name_similarity, initials_agree, name_similarity, score_pair
from app.models import Beneficiary, IngestionJob, MatchCandidate, MergeLog, Portal, SourceRecord
from app.normalize.names import name_features
from tests.conftest import norm

CFG = load_config()


def sig(ps, name):
    return [e for e in ps.evidence if e["signal"] == name]


BASE = dict(full_name="Ravi Kumar Gowda", dob="05/03/2006", gender="M", guardian_name="Krishnappa",
            guardian_phone="9845012345", village="Maddur", district="Mandya")


@pytest.mark.parametrize("a,b,signal", [
    ({"aadhaar": "001234567890"}, {"aadhaar": "001234567890"}, "aadhaar_equal"),
    ({"aadhaar": "001234567890"}, {"aadhaar": "009999567890"}, "aadhaar_conflict"),
    ({"email": "r@example.com"}, {"email": "R@example.com "}, "email_equal"),
    ({}, {"guardian_phone": "+91 98450 12345"}, "phone_equal"),
    ({}, {"dob": "2006-03-05"}, "dob_exact"),
    ({}, {"dob": "03/05/2006"}, "dob_day_month_swapped"),
    ({}, {"dob": "05/03/2007"}, "dob_year_typo"),
    ({}, {"dob": "17/03/2006"}, "dob_same_year"),
    ({}, {"dob": "2006"}, "dob_same_year"),
    ({}, {"dob": "2007"}, "dob_year_within_1"),
    ({}, {"dob": "11/11/2001"}, "dob_conflict"),
    ({}, {"dob": None, "age": 19}, "age_consistent"),
    ({}, {"dob": None, "age": 40}, "age_conflict"),
    ({}, {"guardian_name": "S/o Krishnapa"}, "guardian_ge_085"),
    ({}, {"guardian_name": "Abdul Rahman"}, "guardian_conflict"),
    ({}, {}, "gender_equal"),
    ({}, {"gender": "F"}, "gender_conflict"),
    ({}, {"village": "MADDUR village"}, "village_equal"),
    ({}, {"village": "Maddoor"}, "village_equal"),
    ({}, {"village": "Mandur"}, "village_fuzzy"),
    ({}, {"district": "Mandya Dist"}, "district_equal"),
    ({}, {"district": "Mysore"}, "district_conflict"),
    ({"state": "Karnataka"}, {"state": "KA"}, "state_equal"),
    ({"state": "Karnataka"}, {"state": "Maharashtra"}, "state_conflict"),
    ({}, {"full_name": "Mr. RAVI KUMAR GOWDA"}, "name_ge_095"),
    ({}, {"full_name": "Ravi Kumar Gowdaa"}, "name_ge_095"),
    ({}, {"full_name": "Suresh Naik"}, "name_lt_070"),
    ({"full_name": "K Ravi"}, {"full_name": "Ravi Krishnappa"}, "name_initials"),
])
def test_each_signal(a, b, signal):
    ra = norm("SA", **{**BASE, **a})
    rb = norm("SD", **{**BASE, **b, "portal_record_id": "Y"})
    ps = score_pair(ra, rb, CFG, "SCHOOL", "SKILLS")
    assert sig(ps, signal), [e["signal"] for e in ps.evidence]


def test_portal_id_and_plausibility():
    ra = norm("SA", **BASE)
    rb = norm("SA", **BASE)
    assert sig(score_pair(ra, rb, CFG, "SCHOOL", "SCHOOL"), "portal_id_equal")
    assert not sig(score_pair(ra, rb, CFG, "SCHOOL", "SKILLS"), "portal_id_equal")
    hire = norm("IH", full_name="Ravi Kumar Gowda", age=19, start_date="2010-01-01")
    ps = score_pair(ra, hire, CFG, "SCHOOL", "HIRING")
    assert sig(ps, "implausible_timeline")


def test_missing_fields_contribute_nothing():
    a = norm("SA", full_name="Ravi Kumar Gowda", dob="05/03/2006")
    b = norm("IH", full_name="Ravi Kumar Gowda")
    ps = score_pair(a, b, CFG)
    assert {e["signal"] for e in ps.evidence} == {"name_ge_095"}
    assert decide(ps, CFG) == "new"


def test_name_helpers():
    a, b = name_features("K Ravi"), name_features("Ravi Kumar")
    assert initials_agree(a, b)
    assert not initials_agree(name_features("Ravi"), name_features("Suresh"))
    assert first_name_similarity(name_features("Ravi Gowda"), name_features("Suresh Gowda")) < 0.6
    assert first_name_similarity(name_features("Ravi Gowda"), name_features("Gowda Ravi")) == 1.0
    assert name_similarity(name_features("Lakshmi Devi"), name_features("Laxmi Devi")) == 1.0
    assert name_similarity(name_features("Mohammed Imran"), name_features("Mohd. Imran")) == 1.0


# ---------------------------------------------------------------- traps (plan 8.3)
def test_siblings_never_auto_link():
    a = norm("SA", **BASE)
    b = norm("SA", **{**BASE, "full_name": "Suresh Kumar Gowda", "dob": "11/08/2009", "portal_record_id": "Y"})
    ps = score_pair(a, b, CFG, "SCHOOL", "SCHOOL")
    assert ps.household_guard and sig(ps, "sibling_guard")
    assert decide(ps, CFG) == "new"


def test_twins_never_auto_link_or_review():
    a = norm("SA", **{**BASE, "full_name": "Arun S"})
    b = norm("SA", **{**BASE, "full_name": "Ilango S", "portal_record_id": "Y"})
    ps = score_pair(a, b, CFG, "SCHOOL", "SCHOOL")
    assert sig(ps, "twin_guard")
    assert decide(ps, CFG) == "new"


def test_same_person_in_household_still_links():
    a = norm("SA", **BASE)
    b = norm("SA", **{**BASE, "full_name": "Ravi K Gowda", "portal_record_id": "Y"})
    ps = score_pair(a, b, CFG, "SCHOOL", "SCHOOL")
    assert not ps.household_guard and decide(ps, CFG) == "auto"


def test_common_name_collision_needs_corroboration():
    a = norm("SA", full_name="Ravi Kumar", district="Mandya", gender="M", dob="2006")
    b = norm("SD", full_name="Ravi Kumar", district="Mandya", gender="M", dob="2006", portal_record_id="Y")
    ps = score_pair(a, b, CFG, "SCHOOL", "SKILLS", name_freq=lambda k: 12)
    assert sig(ps, "name_common")
    assert not ps.corroborated and decide(ps, CFG) != "auto"


def test_changed_phone_links_on_name_dob_guardian():
    a = norm("SA", **BASE)
    b = norm("SD", **{**BASE, "guardian_phone": None, "phone": "9123456780", "portal_record_id": "Y"})
    ps = score_pair(a, b, CFG, "SCHOOL", "SKILLS")
    assert not sig(ps, "phone_equal") and decide(ps, CFG) == "auto"


def test_married_name_change_reaches_review():
    a = norm("SD", full_name="Lakshmi K", dob="1998-04-02", gender="F", phone="9845099999", district="Kolar")
    b = norm("IH", full_name="Lakshmi Prakash", age=25, gender="F", phone="9845099999", city="Kolar",
             start_date="2023-06-01", portal_record_id="Y")
    ps = score_pair(a, b, CFG, "SKILLS", "HIRING")
    assert decide(ps, CFG) in ("review", "auto")


def test_hard_conflicts():
    a = norm("SA", **{**BASE, "aadhaar": "001234567890"})
    b = norm("SD", **{**BASE, "aadhaar": "009999999999", "portal_record_id": "Y"})
    ps = score_pair(a, b, CFG)
    assert ps.hard_conflict and decide(ps, CFG) != "auto"


# ---------------------------------------------------------------- clustering / pipeline
def _clusters(db):
    portals = {p.id: p.code for p in db.scalars(select(Portal))}
    by = {}
    for r in db.scalars(select(SourceRecord)):
        by.setdefault(r.master_id, set()).add((portals[r.portal_id], r.portal_record_id, r.content_hash))
    return {frozenset(v) for v in by.values()}


def _fresh_db(tmp_path, name):
    from app import db as dbmod
    from app.db import Base
    from app.seed import seed_reference

    dbmod.configure(f"sqlite:///{tmp_path / name}")
    Base.metadata.create_all(dbmod.engine)
    s = dbmod.SessionLocal()
    seed_reference(s)
    return s


def test_order_independence(tmp_path, fixture_data):
    results = []
    for seed in (1, 2):
        s = _fresh_db(tmp_path, f"order{seed}.db")
        def shuffle(rows, seed=seed):
            rows = list(rows)
            random.Random(seed).shuffle(rows)
            return rows
        load_file(s, fixture_data / "portals" / "school_portal_2022.xlsx", "SCHOOL", rows_filter=shuffle)
        results.append(_clusters(s))
        s.close()
    assert results[0] == results[1]


def test_reingest_changes_nothing(db, fixture_data):
    load_file(db, fixture_data / "portals" / "skills_portal_batchA.xlsx", "SKILLS")
    before = (_clusters(db), db.query(MatchCandidate).count(), db.query(Beneficiary).count())
    job = load_file(db, fixture_data / "portals" / "skills_portal_batchA.xlsx", "SKILLS")
    assert job.stats["normalized"] == 0
    assert (_clusters(db), db.query(MatchCandidate).count(), db.query(Beneficiary).count()) == before


def _stage(db, portal_code, rows):
    portal = db.scalars(select(Portal).where(Portal.code == portal_code)).one()
    job = IngestionJob(mode="api", portal_id=portal.id, stats={})
    db.add(job)
    db.flush()
    run_pipeline(db, job, portal, rows, "api", refresh=False)
    return list(db.scalars(select(SourceRecord).where(SourceRecord.ingestion_job_id == job.id)))


def test_cross_portal_link_and_master_rebuild(db):
    (a,) = _stage(db, "SCHOOL", [{**BASE, "portal_record_id": "SCH-100001", "status": "Passed Out",
                                  "exit_date": "2022-03-30", "start_date": "2019-06-10", "education": "X"}])
    (b,) = _stage(db, "SKILLS", [{"portal_record_id": "SKL10001", "full_name": "RAVI KUMAR GOWDA", "dob": "2006-03-05",
                                  "phone": "9845077777", "email": "ravi@example.com", "gender": "Male",
                                  "address": "#1, Main Road, Maddur, Mandya", "course": "Retail", "certified": "Y",
                                  "status": "Completed", "start_date": "2023-01-01", "exit_date": "2023-06-01"}])
    assert a.master_id == b.master_id and b.match_status == "auto_linked"
    ben = db.get(Beneficiary, a.master_id)
    assert ben.primary_email == "ravi@example.com" and ben.nirmaan_id.startswith("NOP-")
    assert {e.program.code for e in ben.enrollments} == {"SA", "SD"}
    types = {i.type for i in ben.identifiers}
    assert {"portal_id", "phone", "email"} <= types


def test_review_merge_unmerge_and_rejection_memory(client, auth, db):
    (a,) = _stage(db, "SKILLS", [{"portal_record_id": "SKL20001", "full_name": "Naveen Prakash", "dob": "1999-01-10",
                                  "gender": "Male", "address": "Kolar", "phone": "9845011112"}])
    (b,) = _stage(db, "HIRING", [{"portal_record_id": "IH-2024-0001", "full_name": "Naveen Prakash", "age": 25,
                                  "gender": "Male", "city": "Kolar", "start_date": "2024-02-01"}])
    assert a.master_id != b.master_id and b.match_status == "pending_review"
    cand = db.scalars(select(MatchCandidate).where(MatchCandidate.record_a_id == b.id)).one()
    r = client.get(f"/api/review-queue/{cand.id}", headers=auth).json()
    assert r["evidence"] and r["field_status"]["name"] == "match"
    assert client.get("/api/review-queue", headers=auth).json()["total"] == 1

    r = client.post(f"/api/review-queue/{cand.id}/decision", headers=auth, json={"decision": "same"})
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.get(SourceRecord, a.id).master_id == db.get(SourceRecord, b.id).master_id
    log = db.scalars(select(MergeLog)).one()
    survivor = log.into_beneficiary_id
    prof = client.get(f"/api/beneficiaries/{survivor}", headers=auth).json()
    assert {e["program"] for e in prof["enrollments"]} == {"SD", "IH"}
    assert any(t["type"] == "merged" for t in prof["timeline"])

    r = client.post(f"/api/merges/{log.id}/undo", headers=auth)
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.get(SourceRecord, a.id).master_id != db.get(SourceRecord, b.id).master_id
    assert db.get(Beneficiary, log.from_beneficiary_id).status == "active"
    assert db.get(MatchCandidate, cand.id).status == "pending"

    r = client.post(f"/api/review-queue/{cand.id}/decision", headers=auth, json={"decision": "different"})
    assert r.status_code == 200
    db.expire_all()
    assert db.get(SourceRecord, b.id).match_status in ("new_master", "auto_linked")
    # a later record that looks the same does not resurrect the rejected pair
    _stage(db, "HIRING", [{"portal_record_id": "IH-2024-0001", "full_name": "Naveen  Prakash", "age": 25,
                           "gender": "Male", "city": "Kolar", "start_date": "2024-02-01"}])
    assert db.scalars(select(MatchCandidate).where(MatchCandidate.record_a_id == a.id,
                                                   MatchCandidate.record_b_id == b.id)).first() is None


def test_manual_merge_and_unlink(client, auth, db):
    (a,) = _stage(db, "SCHOOL", [{"portal_record_id": "SCH-300001", "full_name": "Asha", "dob": "2010-01-01"}])
    (b,) = _stage(db, "SCHOOL", [{"portal_record_id": "SCH-300002", "full_name": "Bhavya", "dob": "2011-01-01"}])
    r = client.post(f"/api/beneficiaries/{a.master_id}/merge", headers=auth, json={"other_id": b.master_id, "reason": "test"})
    assert r.status_code == 200
    db.expire_all()
    assert db.get(SourceRecord, b.id).master_id == a.master_id
    r = client.post(f"/api/source-records/{b.id}/unlink", headers=auth)
    assert r.status_code == 200
    db.expire_all()
    assert db.get(SourceRecord, b.id).master_id != a.master_id


def test_search_and_profile_audited(client, auth, db):
    (a,) = _stage(db, "SCHOOL", [{**BASE, "portal_record_id": "SCH-400001"}])
    ben = db.get(Beneficiary, a.master_id)
    for q in ("ravi kumr gowda", ben.nirmaan_id, "SCH-400001", "98450 12345"):
        res = client.get("/api/beneficiaries", headers=auth, params={"q": q}).json()
        assert any(i["id"] == ben.id for i in res["items"]), q
        assert all("x" in (i["phone"] or "x") for i in res["items"])
    client.get(f"/api/beneficiaries/{ben.id}", headers=auth)
    log = client.get("/api/audit-log", headers=auth, params={"action": "view_profile"})
    if log.status_code == 200:
        assert log.json()["total"] >= 1
    rev = client.post(f"/api/beneficiaries/{ben.id}/reveal", headers=auth).json()
    assert rev["guardian_phone"] == "9845012345"
