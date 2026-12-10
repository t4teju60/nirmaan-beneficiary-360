"""Milestone 10: recipients, templates, preview, consent / opt-out / dedupe, dry run, retries."""
from datetime import date

import pytest
from sqlalchemy import select

from app.eligibility.engine import refresh_suggestions
from app.models import Beneficiary, Event, MessageTemplate, NextStageSuggestion, Notification
from app.notify.service import render, resolve_recipient
from app.worker import run_pending
from tests.test_eligibility import _as_of, _school_completer


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("SEND_RATE_PER_SECOND", "0")
    _as_of(monkeypatch)
    yield
    get_settings.cache_clear()


def test_render_and_fallback(db):
    assert render("Hi {{name}}, {{ program_name }}!{{missing}}", {"name": "Asha", "program_name": "SD"}) == "Hi Asha, SD!"
    from app.notify.service import find_template

    assert find_template(db, "eligible_next_stage", "sms", "kn").language == "kn"
    db.query(MessageTemplate).filter_by(code="reminder", language="hi").delete()
    assert find_template(db, "reminder", "sms", "hi").language == "en"


def test_minor_goes_to_guardian():
    b = Beneficiary(nirmaan_id="NOP-1", full_name="A", dob=date(2012, 1, 1), primary_phone="9800000001",
                    guardian_phone="9800000002")
    assert resolve_recipient(b, "sms") == ("9800000002", "guardian")
    b.dob = date(2000, 1, 1)
    assert resolve_recipient(b, "sms") == ("9800000001", "self")
    b.primary_phone = None
    assert resolve_recipient(b, "whatsapp") == ("9800000002", "guardian")
    assert resolve_recipient(b, "email") == (None, "none")


def _setup(db, n=3):
    for i in range(n):
        _school_completer(db, f"SCH-60000{i}", full_name=["Kavya Gowda", "Ravi Naik", "Imran Khan"][i],
                          guardian_phone=f"98450{i}1111", dob=f"0{i + 1}/03/2005", guardian_name=["Ramappa", "Somanna", "Iqbal"][i])
    refresh_suggestions(db)
    return list(db.scalars(select(NextStageSuggestion)))


def test_preview_send_dedupe_and_skips(db, client, auth):
    sugg = _setup(db)
    assert len(sugg) == 3
    b0 = db.get(Beneficiary, sugg[0].beneficiary_id)
    b0.consent_contact = False
    db.commit()
    client.post("/api/opt-outs", headers=auth, json={"contact": "+91 98450 21111", "reason": "asked"})
    body = {"template_code": "eligible_next_stage", "channel": "sms"}
    pv = client.post("/api/campaigns/preview", headers=auth, json=body).json()
    assert pv["total"] == 3 and pv["will_send"] == 1
    assert pv["skipped"]["skipped_no_consent"] == 1 and pv["skipped"]["skipped_opted_out"] == 1
    s = pv["samples"][0]
    assert "Skill Development" in s["body"] and "{{" not in s["body"] and "xxxxx" in s["recipient"]
    assert pv["dry_run"] is True
    r = client.post("/api/campaigns", headers=auth, json=body).json()
    run_pending()
    c = client.get(f"/api/campaigns/{r['campaign_id']}", headers=auth).json()
    assert c["status"] == "done" and c["counts"]["dry_run"] == 1
    db.expire_all()
    sent = db.scalars(select(Notification).where(Notification.status == "dry_run")).one()
    assert db.get(NextStageSuggestion, sent.suggestion_id).status == "contacted"
    assert db.scalars(select(Event).where(Event.type == "contacted")).first() is not None
    # the same template again within 14 days is skipped (suggestion is now contacted, so select it explicitly)
    pv2 = client.post("/api/campaigns/preview", headers=auth, json={**body, "filter": {"status": "contacted"}}).json()
    assert pv2["skipped"]["skipped_duplicate"] == 1 and pv2["will_send"] == 0
    assert client.post("/api/campaigns", headers=auth, json={**body, "filter": {"status": "contacted"}}).status_code == 422
    # profile shows the message
    prof = client.get(f"/api/beneficiaries/{sent.beneficiary_id}", headers=auth).json()
    assert prof["messages"][0]["status"] == "dry_run"


def test_failure_and_retry(db, client, auth, monkeypatch):
    from app.config import get_settings

    _setup(db, 1)
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("SMS_PROVIDER", "acme")  # stub provider raises
    get_settings.cache_clear()
    r = client.post("/api/campaigns", headers=auth, json={"template_code": "eligible_next_stage", "channel": "sms"}).json()
    run_pending()
    n = db.scalars(select(Notification)).one()
    db.refresh(n)
    assert n.status == "failed" and "not implemented" in n.error and n.attempts == 1
    monkeypatch.setenv("SMS_PROVIDER", "")
    get_settings.cache_clear()
    assert client.post("/api/notifications/retry", headers=auth, json={"campaign_id": r["campaign_id"]}).json()["requeued"] == 1
    run_pending()
    db.refresh(n)
    assert n.status == "sent" and n.provider_message_id.startswith("console-") and n.attempts == 2


def test_template_edit_and_validation(db, client, auth):
    t = client.get("/api/templates", headers=auth).json()[0]
    r = client.put(f"/api/templates/{t['id']}", headers=auth, json={"body": "Hello {{name}}"})
    assert r.json()["body"] == "Hello {{name}}"
    assert client.post("/api/campaigns/preview", headers=auth, json={"template_code": "nope", "channel": "sms"}).status_code == 422
    assert client.post("/api/campaigns/preview", headers=auth, json={"template_code": t["code"], "channel": "fax"}).status_code == 422
