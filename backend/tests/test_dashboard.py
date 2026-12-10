"""Milestone 11: dashboard aggregates reconcile with the underlying tables."""
from sqlalchemy import func, select

from app.ingest.loader import load_directory
from app.models import Beneficiary, Enrollment, SourceRecord


def test_dashboard_totals_reconcile(db, client, auth, fixture_data, monkeypatch):
    from tests.test_eligibility import _as_of

    _as_of(monkeypatch)
    load_directory(db, fixture_data)
    from app.eligibility.engine import refresh_suggestions

    refresh_suggestions(db)
    d = client.get("/api/dashboard", headers=auth).json()
    k = d["kpis"]
    active = db.scalar(select(func.count()).select_from(Beneficiary).where(Beneficiary.status == "active"))
    assert k["beneficiaries"] == active > 100
    assert k["source_records"] == db.scalar(select(func.count()).select_from(SourceRecord))
    assert sum(k["records_per_portal"].values()) == k["source_records"]
    assert sum(r["total"] for r in d["geography"]) == k["beneficiaries"]
    n_enr = db.scalar(select(func.count()).select_from(Enrollment))
    assert sum(sum(v.values()) for v in d["status"].values()) == n_enr
    assert k["active_enrollments"] == db.scalar(select(func.count()).select_from(Enrollment).where(Enrollment.status == "active"))
    assert sum(sum(r[c] for c in ("SA", "SD", "IH")) for r in d["trend"]) <= n_enr
    stages = {s["code"]: s["people"] for s in d["funnel"]["stages"]}
    assert d["funnel"]["flows"]["SA->SD"] <= min(stages["SA"], stages["SD"])
    assert sum(d["quality"]["match_status"].values()) == k["source_records"]
    assert k["open_suggestions"] > 0 and d["activity"]

    # filters narrow the population consistently
    dist = d["geography"][0]["district"]
    f = client.get("/api/dashboard", headers=auth, params={"district": dist}).json()
    assert f["kpis"]["beneficiaries"] == d["geography"][0]["total"]
    sd = client.get("/api/dashboard", headers=auth, params={"program": "SD"}).json()
    assert sd["kpis"]["beneficiaries"] == stages["SD"]
    assert set(sd["status"]["SA"].values()) <= {0} or sd["status"]["SA"] == {}
    dr = client.get("/api/dashboard", headers=auth, params={"date_from": "2030-01-01"}).json()
    assert dr["kpis"]["beneficiaries"] == 0
