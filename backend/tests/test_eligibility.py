"""Milestone 6: rule evaluator, suggestions, refresh job, rules API."""
import pytest
from sqlalchemy import select

from app.eligibility.engine import refresh_suggestions
from app.eligibility.evaluator import RuleError, evaluate, validate
from app.models import Beneficiary, Event, NextStageSuggestion
from tests.test_matching import _stage

def _as_of(monkeypatch, d="2025-06-30"):
    from app.config import get_settings

    monkeypatch.setenv("AS_OF_DATE", d)
    get_settings.cache_clear()


CTX = {"age": 17, "education_ordinal": 10, "district": "Mandya", "has_enrollment_in": {"SA"},
       "current_enrollment": {"status": "completed", "months_since_exit": 3, "program_data": {"certified": True}}}


@pytest.mark.parametrize("leaf,expected", [
    ({"field": "age", "op": ">=", "value": 16}, True),
    ({"field": "age", "op": ">", "value": 17}, False),
    ({"field": "age", "op": "<", "value": 18}, True),
    ({"field": "age", "op": "<=", "value": 16}, False),
    ({"field": "age", "op": "between", "value": [16, 18]}, True),
    ({"field": "district", "op": "==", "value": "Mandya"}, True),
    ({"field": "district", "op": "!=", "value": "Mandya"}, False),
    ({"field": "district", "op": "in", "value": ["Kolar", "Mandya"]}, True),
    ({"field": "district", "op": "not_in", "value": ["Kolar"]}, True),
    ({"field": "has_enrollment_in", "op": "not", "value": "SD"}, True),
    ({"field": "has_enrollment_in", "op": "has", "value": "SA"}, True),
    ({"field": "current_enrollment.status", "op": "in", "value": ["completed", "dropped_out"]}, True),
    ({"field": "current_enrollment.program_data.certified", "op": "==", "value": True}, True),
    ({"field": "current_enrollment.months_since_exit", "op": "<=", "value": 2}, False),
    ({"field": "gender", "op": "exists"}, False),
    ({"field": "gender", "op": "not_exists"}, True),
    ({"field": "gender", "op": ">", "value": 1}, False),  # missing values never pass comparisons
])
def test_leaf_ops(leaf, expected):
    validate(leaf)
    assert evaluate(leaf, CTX) is expected


def test_combinators_and_trace():
    rule = {"all": [{"field": "age", "op": ">=", "value": 16},
                    {"any": [{"field": "district", "op": "==", "value": "Kolar"}, {"not": {"field": "age", "op": ">", "value": 30}}]}]}
    trace = []
    assert evaluate(rule, CTX, trace)
    assert len(trace) == 3 and all("actual" in t for t in trace)


@pytest.mark.parametrize("bad", [
    {}, {"all": []}, {"field": "age"}, {"field": "salary", "op": "==", "value": 1}, {"field": "age", "op": "~", "value": 1},
    {"field": "age", "op": "in", "value": 3}, {"field": "age", "op": "between", "value": [1]}, {"field": "age", "op": "=="},
    "__import__('os')",
])
def test_validation_rejects(bad):
    with pytest.raises(RuleError):
        validate(bad)


def _school_completer(db, pid="SCH-500001", **over):
    row = {"portal_record_id": pid, "full_name": "Kavya Gowda", "dob": "05/03/2005", "gender": "F",
           "guardian_name": "Ramappa", "guardian_phone": "9845011111", "village": "Maddur", "district": "Mandya",
           "education": "Class 10", "start_date": "2017-06-10", "status": "Passed Out", "exit_date": "2021-03-28", **over}
    (r,) = _stage(db, "SCHOOL", [row])
    return r


def test_suggestion_created_with_reasons_and_idempotent(db, monkeypatch):
    _as_of(monkeypatch)
    r = _school_completer(db)
    stats = refresh_suggestions(db)
    assert stats["created"] == 1
    s = db.scalars(select(NextStageSuggestion)).one()
    assert s.to_program.code == "SD"
    assert s.reasons[0] == "Completed School Adoption in Mar 2021"
    assert "Age 20" in s.reasons and "Class 10 passed" in s.reasons
    assert db.scalars(select(Event).where(Event.type == "suggested")).first() is not None
    assert refresh_suggestions(db)["created"] == 0
    assert db.query(NextStageSuggestion).count() == 1


def test_not_eligible_young_or_already_enrolled(db, monkeypatch):
    _as_of(monkeypatch)
    _school_completer(db, "SCH-500002", full_name="Bhavya", dob="01/01/2012", education="Class 7")
    refresh_suggestions(db)
    assert db.query(NextStageSuggestion).count() == 0


def test_enrollment_closes_suggestion(db, client, auth, monkeypatch):
    _as_of(monkeypatch)
    r = _school_completer(db)
    refresh_suggestions(db)
    s = db.scalars(select(NextStageSuggestion)).one()
    res = client.patch(f"/api/suggestions/{s.id}", headers=auth, json={"status": "contacted"})
    assert res.status_code == 200
    res = client.patch(f"/api/suggestions/{s.id}", headers=auth, json={"status": "enrolled"}).json()
    assert res["prompt_create_enrollment"] and res["program_code"] == "SD"
    res = client.post(f"/api/beneficiaries/{r.master_id}/enrollments", headers=auth, json={"program_code": "SD"})
    assert res.status_code == 200
    assert client.patch(f"/api/suggestions/{s.id}", headers=auth, json={"status": "bogus"}).status_code == 409


def test_rule_edit_changes_suggestions_on_refresh(db, client, auth, monkeypatch):
    _as_of(monkeypatch)
    _school_completer(db)
    client.post("/api/suggestions/refresh", headers=auth)
    assert client.get("/api/suggestions", headers=auth).json()["total"] == 1
    rules = client.get("/api/eligibility-rules", headers=auth).json()
    sa_sd = next(r for r in rules if r["from_program"] == "SA" and r["to_program"] == "SD")
    new_rule = {"all": [{"field": "age", "op": ">=", "value": 21}] + sa_sd["rule_json"]["all"][1:]}
    r = client.put(f"/api/eligibility-rules/{sa_sd['id']}", headers=auth, json={"rule_json": new_rule})
    assert r.status_code == 200 and r.json()["version"] == 2
    client.post("/api/suggestions/refresh", headers=auth)
    assert client.get("/api/suggestions", headers=auth).json()["total"] == 0
    assert client.get("/api/suggestions", headers=auth, params={"status": "dismissed"}).json()["total"] == 1
    bad = client.put(f"/api/eligibility-rules/{sa_sd['id']}", headers=auth, json={"rule_json": {"field": "x", "op": "=="}})
    assert bad.status_code == 422


def test_rule_test_endpoint_and_consent(db, client, auth, monkeypatch):
    _as_of(monkeypatch)
    r = _school_completer(db)
    ben = db.get(Beneficiary, r.master_id)
    rules = client.get("/api/eligibility-rules", headers=auth).json()
    res = client.post("/api/eligibility-rules/test", headers=auth,
                      json={"rule_id": rules[0]["id"], "nirmaan_id": ben.nirmaan_id}).json()
    assert res["passed"] and res["trace"] and res["context"]["age"] == 20
    refresh_suggestions(db)
    client.patch(f"/api/beneficiaries/{ben.id}", headers=auth, json={"consent_cross_program": False})
    item = client.get("/api/suggestions", headers=auth).json()["items"][0]
    assert "no cross-program consent" in item["reasons"][0]
