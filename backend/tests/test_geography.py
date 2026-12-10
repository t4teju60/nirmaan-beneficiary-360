"""Tests for Geographical Analysis & Planning endpoints, state_aliases, and geo_state_program_agg view."""
from __future__ import annotations

from sqlalchemy import select, text

from app.models import Beneficiary, StateAlias
from app.seed import seed_local_data
from tests.test_matching import _stage


def test_state_aliases_and_geo_view_exist(db):
    orissa = db.get(StateAlias, "orissa")
    uttaranchal = db.get(StateAlias, "uttaranchal")
    assert orissa is not None and orissa.canonical_state == "Odisha"
    assert uttaranchal is not None and uttaranchal.canonical_state == "Uttarakhand"

    rows = db.execute(text("SELECT state, program_code, total_beneficiaries FROM geo_state_program_agg")).all()
    assert isinstance(rows, list)


def test_geo_states_and_single_state_with_identity_links_and_aliases(client, auth, db):
    seed_local_data(db)

    # Add an Odisha record spelled 'Orissa' and a Telangana cross-portal person
    _stage(db, "SCHOOL", [{
        "portal_record_id": "SCH-880001",
        "full_name": "Subhashree Mohanty",
        "dob": "2006-05-10",
        "gender": "F",
        "district": "Cuttack",
        "state": "Orissa",
        "school_name": "Govt HS Cuttack",
        "status": "Completed",
        "start_date": "2020-06-01",
        "exit_date": "2023-03-25",
    }])
    _stage(db, "SCHOOL", [{
        "portal_record_id": "SCH-880002",
        "full_name": "Karthik Reddy",
        "dob": "2006-05-14",
        "gender": "M",
        "phone": "9988776655",
        "district": "Hyderabad",
        "state": "Telangana",
        "school_name": "ZPHS Uppal",
        "status": "Completed",
        "start_date": "2020-06-01",
        "exit_date": "2023-03-25",
    }])
    _stage(db, "SKILLS", [{
        "portal_record_id": "SKL88002",
        "full_name": "Karthik Reddy",
        "dob": "2006-05-14",
        "gender": "Male",
        "phone": "9988776655",
        "district": "Hyderabad",
        "state": "TG",
        "course": "Retail",
        "certified": "Y",
        "status": "Completed",
        "start_date": "2024-01-10",
        "exit_date": "2024-06-01",
    }])

    # Ensure raw 'Orissa' variant on beneficiary also maps to canonical Odisha via state_aliases
    subhashree = db.scalars(select(Beneficiary).where(Beneficiary.full_name == "Subhashree Mohanty")).one()
    subhashree.state = "Orissa"
    db.commit()

    r_all = client.get("/api/geo/states", headers=auth)
    assert r_all.status_code == 200, r_all.text
    body = r_all.json()
    by_st = {s["state"]: s for s in body["states"]}

    assert "Karnataka" in by_st
    assert "Odisha" in by_st and "Orissa" not in by_st
    assert by_st["Odisha"]["schools_adopted"] == 1
    # Karthik Reddy across SA and SD must count as 1 distinct beneficiary in Telangana
    assert by_st["Telangana"]["total_beneficiaries"] == 1
    assert by_st["Telangana"]["by_program"]["school_adoption"] == 1
    assert by_st["Telangana"]["by_program"]["skill_development"] == 1
    assert by_st["Telangana"]["transition_rate"] == 100.0
    assert body["aliases"]["orissa"] == "Odisha"
    assert body["aliases"]["uttaranchal"] == "Uttarakhand"

    # Single state lookup resolves alias 'Orissa' -> 'Odisha'
    r_odisha = client.get("/api/geo/states/Orissa", headers=auth)
    assert r_odisha.status_code == 200
    od = r_odisha.json()
    assert od["state"] == "Odisha"
    assert od["total_beneficiaries"] == 1
    assert od["by_program"] == {"school_adoption": 1, "skill_development": 0, "impact_hiring": 0}
    assert od["districts_covered"] == 1
    assert od["top_districts"][0]["district"] == "Cuttack"
    assert isinstance(od["bottom_districts"], list)
    assert isinstance(od["projects"], list)
    assert isinstance(od["gaps"], list)
    assert isinstance(od["suggested_next_districts"], list)

    # Program filter narrows counts
    r_ih = client.get("/api/geo/states/Telangana", headers=auth, params={"program": "IH"})
    assert r_ih.status_code == 200
    assert r_ih.json()["total_beneficiaries"] == 0

    # Unpopulated state returns clean zeroed 200 payload (no crash / no 404 console error)
    r_rj = client.get("/api/geo/states/Rajasthan", headers=auth)
    assert r_rj.status_code == 200
    assert r_rj.json()["state"] == "Rajasthan"
    assert r_rj.json()["total_beneficiaries"] == 0
    assert r_rj.json()["has_district_data"] is False

