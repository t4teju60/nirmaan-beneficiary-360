"""End-to-end verification tests for 3-role RBAC, 3 dashboards, projects, merge_requests, identity_links, and unmerge."""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select

from app.models import (
    AppLog,
    AppUser,
    Beneficiary,
    Enrollment,
    IdentityLink,
    MergeRequest,
    Milestone,
    Program,
    Project,
    ProjectAssignment,
)


def _login(client, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_three_seeded_users_and_dashboards_rbac(client, db):
    from app.seed import seed_local_data

    seed_local_data(db)

    admin_h = _login(client, "admin@nirmaan.local", "admin123")
    pm_h = _login(client, "pm@nirmaan.local", "pm123")
    field_h = _login(client, "field@nirmaan.local", "field123")

    # /api/auth/me returns role & dashboard path
    assert client.get("/api/auth/me", headers=admin_h).json()["dashboard_path"] == "/dashboard/admin"
    assert client.get("/api/auth/me", headers=pm_h).json()["dashboard_path"] == "/dashboard/pm"
    assert client.get("/api/auth/me", headers=field_h).json()["dashboard_path"] == "/dashboard/field"

    # Admin can access all 3 dashboards + users + app_logs
    assert client.get("/api/dashboard/admin", headers=admin_h).status_code == 200
    assert client.get("/api/dashboard/pm", headers=admin_h).status_code == 200
    assert client.get("/api/dashboard/field", headers=admin_h).status_code == 200
    assert client.get("/api/users", headers=admin_h).status_code == 200
    assert client.get("/api/app-logs", headers=admin_h).status_code == 200

    # Project Manager can access PM dashboard, gets 403 on Admin/Field dashboards, users, app_logs
    pm_dash = client.get("/api/dashboard/pm", headers=pm_h)
    assert pm_dash.status_code == 200
    pm_names = {p["name"] for p in pm_dash.json()["projects"]}
    assert "Bengaluru Impact Hiring Drive" not in pm_names  # Admin-only project hidden from PM
    assert "Bengaluru North School Cohort 2025" in pm_names
    assert client.get("/api/dashboard/admin", headers=pm_h).status_code == 403
    assert client.get("/api/dashboard/field", headers=pm_h).status_code == 403
    assert client.get("/api/users", headers=pm_h).status_code == 403
    assert client.get("/api/app-logs", headers=pm_h).status_code == 403

    # Field Operator can access Field dashboard only, gets 403 on Admin/PM dashboards, project create, merge, users
    f_dash = client.get("/api/dashboard/field", headers=field_h)
    assert f_dash.status_code == 200
    f_names = {p["name"] for p in f_dash.json()["assigned_projects"]}
    assert f_names == {"Bengaluru North School Cohort 2025"}
    assert client.get("/api/dashboard/admin", headers=field_h).status_code == 403
    assert client.get("/api/dashboard/pm", headers=field_h).status_code == 403
    assert client.get("/api/users", headers=field_h).status_code == 403
    assert client.get("/api/merge-requests", headers=field_h).status_code == 403
    assert client.post("/api/projects", headers=field_h, json={"program_code": "SA", "name": "Blocked"}).status_code == 403


def test_project_scoping_and_field_operator_restrictions(client, db):
    from app.seed import seed_local_data

    seed_local_data(db)
    admin_h = _login(client, "admin@nirmaan.local", "admin123")
    pm_h = _login(client, "pm@nirmaan.local", "pm123")
    field_h = _login(client, "field@nirmaan.local", "field123")

    # PM creates a new project
    r_proj = client.post(
        "/api/projects",
        headers=pm_h,
        json={"program_code": "SD", "name": "Hubballi Skills 2025", "centre": "Hubballi", "cohort": "H1"},
    )
    assert r_proj.status_code == 201, r_proj.text
    new_proj_id = r_proj.json()["id"]

    # Field operator is NOT assigned to Hubballi Skills 2025 yet -> 403 on project and beneficiary creation
    assert client.get(f"/api/projects/{new_proj_id}", headers=field_h).status_code == 403
    assert (
        client.post(
            f"/api/projects/{new_proj_id}/beneficiaries",
            headers=field_h,
            json={"full_name": "Test Person", "phone": "9845099901"},
        ).status_code
        == 403
    )

    # Admin-created project is also 403 for PM who does not manage it
    admin_proj = db.scalars(select(Project).where(Project.name == "Bengaluru Impact Hiring Drive")).one()
    assert client.get(f"/api/projects/{admin_proj.id}", headers=pm_h).status_code == 403

    # Field operator cannot see Admin-only beneficiary (Vikram Rao)
    vikram = db.scalars(select(Beneficiary).where(Beneficiary.full_name == "Vikram Rao")).one()
    assert client.get(f"/api/beneficiaries/{vikram.id}", headers=field_h).status_code == 403
    assert client.get(f"/api/beneficiaries/{vikram.id}", headers=pm_h).status_code == 403
    assert client.get(f"/api/beneficiaries/{vikram.id}", headers=admin_h).status_code == 200


def test_merge_request_flow_rejection_memory_funnel_and_admin_unmerge(client, db):
    from app.seed import seed_reference

    seed_reference(db)
    admin_h = _login(client, "admin@nirmaan.local", "admin123")
    pm_h = _login(client, "pm@nirmaan.local", "pm123")
    field_h = _login(client, "field@nirmaan.local", "field123")

    pm = db.scalars(select(AppUser).where(AppUser.email == "pm@nirmaan.local")).one()
    field = db.scalars(select(AppUser).where(AppUser.email == "field@nirmaan.local")).one()
    sa = db.scalars(select(Program).where(Program.code == "SA")).one()
    sd = db.scalars(select(Program).where(Program.code == "SD")).one()

    # PM creates 2 projects and assigns Field Operator to both
    p1 = Project(program_id=sa.id, name="School Centre A", centre="Dharwad", cohort="C1", created_by=pm.id)
    p2 = Project(program_id=sd.id, name="Skills Centre A", centre="Dharwad", cohort="C2", created_by=pm.id)
    db.add_all([p1, p2])
    db.flush()
    db.add_all([
        ProjectAssignment(project_id=p1.id, user_id=field.id, role="field_operator", assigned_by=pm.id),
        ProjectAssignment(project_id=p2.id, user_id=field.id, role="field_operator", assigned_by=pm.id),
    ])
    db.commit()

    # 1. Field Operator enters Beneficiary 1 in Project 1
    r1 = client.post(
        f"/api/projects/{p1.id}/beneficiaries",
        headers=field_h,
        json={
            "full_name": "Sita Devi",
            "gender": "F",
            "dob": "2005-05-10",
            "phone": "9845055501",
            "source_db": "school_db",
            "source_id": "SCH-501",
        },
    )
    assert r1.status_code == 201, r1.text
    b1_id = r1.json()["id"]
    assert r1.json()["merge_requests_created"] == []

    # 2. Re-entering the SAME (source_db, source_id) checks identity_links first -> reuses b1 without duplicate profile
    r1_again = client.post(
        f"/api/projects/{p1.id}/beneficiaries",
        headers=field_h,
        json={
            "full_name": "Sita Devi",
            "dob": "2005-05-10",
            "phone": "9845055501",
            "source_db": "school_db",
            "source_id": "SCH-501",
        },
    )
    assert r1_again.status_code == 201
    assert r1_again.json()["id"] == b1_id
    assert r1_again.json()["existing_via_identity_link"] is True

    # 3. Field Operator enters Beneficiary 2 in Project 2 with matching phone + dob (different source_id)
    # Must NOT auto-merge; must create pending merge_requests row
    r2 = client.post(
        f"/api/projects/{p2.id}/beneficiaries",
        headers=field_h,
        json={
            "full_name": "Sita D",
            "gender": "F",
            "dob": "2005-05-10",
            "phone": "9845055501",
            "source_db": "skills_db",
            "source_id": "SKL-502",
        },
    )
    assert r2.status_code == 201, r2.text
    b2_id = r2.json()["id"]
    assert b2_id != b1_id
    mrs = r2.json()["merge_requests_created"]
    assert len(mrs) == 1
    mr_id = mrs[0]["id"]

    # Before merge: 2 active beneficiaries in funnel
    admin_before = client.get("/api/dashboard/admin", headers=admin_h).json()
    assert admin_before["summary"]["total_beneficiaries"] == 2

    # 4. Field Operator CANNOT accept/reject merge requests (403)
    assert client.post(f"/api/merge-requests/{mr_id}/accept", headers=field_h).status_code == 403

    # 5. PM rejects first -> marks rejected, does NOT suggest same pair again unless data changes
    rej = client.post(f"/api/merge-requests/{mr_id}/reject", headers=pm_h)
    assert rej.status_code == 200
    assert rej.json()["item"]["status"] == "rejected"

    # Re-patching unchanged field does not create new merge request
    client.patch(f"/api/beneficiaries/{b2_id}", headers=field_h, json={"preferred_language": "hi"})
    assert db.scalar(select(func.count()).select_from(MergeRequest).where(MergeRequest.status == "pending")) == 0

    # Now data changes (name updated to "Sita Devi") -> pair CAN be re-suggested!
    upd = client.patch(f"/api/beneficiaries/{b2_id}", headers=field_h, json={"full_name": "Sita Devi"})
    assert upd.status_code == 200
    new_mr_ids = upd.json()["merge_requests_created"]
    assert len(new_mr_ids) == 1
    mr2_id = new_mr_ids[0]

    # 6. PM accepts the new merge request
    acc = client.post(f"/api/merge-requests/{mr2_id}/accept", headers=pm_h)
    assert acc.status_code == 200, acc.text

    db.expire_all()
    link1 = db.get(IdentityLink, ("school_db", "SCH-501"))
    link2 = db.get(IdentityLink, ("skills_db", "SKL-502"))
    assert link1 is not None and link2 is not None
    assert link1.canonical_beneficiary_id == b1_id
    assert link2.canonical_beneficiary_id == b1_id

    # Both enrollments + milestones moved to b1 with source IDs kept for provenance
    b1_enrs = list(db.scalars(select(Enrollment).where(Enrollment.beneficiary_id == b1_id)))
    assert len(b1_enrs) == 2
    assert {(e.source_db, e.source_id) for e in b1_enrs} == {("school_db", "SCH-501"), ("skills_db", "SKL-502")}
    for e in b1_enrs:
        assert db.scalar(select(func.count()).select_from(Milestone).where(Milestone.enrollment_id == e.id)) >= 1

    # Logged in app_logs
    assert db.scalar(select(func.count()).select_from(AppLog).where(AppLog.action == "merge_approved")) >= 1

    # Funnel count does NOT double count merged beneficiary
    admin_after = client.get("/api/dashboard/admin", headers=admin_h).json()
    assert admin_after["summary"]["total_beneficiaries"] == 1
    pm_after = client.get("/api/dashboard/pm", headers=pm_h).json()
    assert pm_after["kpis"]["total_beneficiaries"] == 1

    # 7. PM CANNOT unmerge (403); only Admin can unmerge!
    assert client.post(f"/api/merge-requests/{mr2_id}/unmerge", headers=pm_h).status_code == 403
    assert client.post(f"/api/merge-requests/{mr2_id}/unmerge", headers=field_h).status_code == 403

    unm = client.post(f"/api/merge-requests/{mr2_id}/unmerge", headers=admin_h)
    assert unm.status_code == 200, unm.text
    db.expire_all()

    # One identity_links row removed, separate profiles restored without deleting enrollments/milestones
    assert db.get(Beneficiary, b1_id).status == "active"
    assert db.get(Beneficiary, b2_id).status == "active"
    assert db.get(IdentityLink, ("skills_db", "SKL-502")) is None
    assert db.get(IdentityLink, ("school_db", "SCH-501")) is not None
    assert db.scalar(select(func.count()).select_from(Enrollment).where(Enrollment.beneficiary_id == b2_id)) == 1
    assert db.scalar(select(func.count()).select_from(AppLog).where(AppLog.action == "unmerge")) >= 1


def test_name_dob_centre_creates_pending_merge_request(client, db):
    from app.seed import seed_reference

    seed_reference(db)
    pm_h = _login(client, "pm@nirmaan.local", "pm123")
    field_h = _login(client, "field@nirmaan.local", "field123")
    pm = db.scalars(select(AppUser).where(AppUser.email == "pm@nirmaan.local")).one()
    field = db.scalars(select(AppUser).where(AppUser.email == "field@nirmaan.local")).one()
    sa = db.scalars(select(Program).where(Program.code == "SA")).one()
    sd = db.scalars(select(Program).where(Program.code == "SD")).one()

    p1 = Project(program_id=sa.id, name="SA Mandya", centre="Mandya", cohort="M1", created_by=pm.id)
    p2 = Project(program_id=sd.id, name="SD Mandya", centre="Mandya", cohort="M2", created_by=pm.id)
    db.add_all([p1, p2])
    db.flush()
    db.add_all([
        ProjectAssignment(project_id=p1.id, user_id=field.id, role="field_operator", assigned_by=pm.id),
        ProjectAssignment(project_id=p2.id, user_id=field.id, role="field_operator", assigned_by=pm.id),
    ])
    db.commit()

    r1 = client.post(
        f"/api/projects/{p1.id}/beneficiaries",
        headers=field_h,
        json={"full_name": "Lakshmi Devi", "dob": "2004-03-15", "phone": "9845012340", "source_id": "S-1"},
    )
    assert r1.status_code == 201
    # Different phone, same name + DOB + centre -> should suggest merge_request
    r2 = client.post(
        f"/api/projects/{p2.id}/beneficiaries",
        headers=field_h,
        json={"full_name": "Laxmi Devi", "dob": "2004-03-15", "phone": "9845099998", "source_id": "S-2"},
    )
    assert r2.status_code == 201
    assert len(r2.json()["merge_requests_created"]) == 1
    assert "Name, DOB, and centre match" in r2.json()["merge_requests_created"][0]["reason"]


def test_beneficiary_state_filter_patch_and_export(client, db):
    from app.seed import seed_local_data

    seed_local_data(db)
    admin_h = _login(client, "admin@nirmaan.local", "admin123")

    res = client.get("/api/beneficiaries", headers=admin_h, params={"state": "Karnataka"})
    assert res.status_code == 200
    data = res.json()
    assert data["states"] == ["Karnataka"]
    assert data["total"] == 5

    bid = data["items"][0]["id"]
    patch_r = client.patch(f"/api/beneficiaries/{bid}", headers=admin_h, json={"state": "MH"})
    assert patch_r.status_code == 200
    prof = client.get(f"/api/beneficiaries/{bid}", headers=admin_h).json()
    assert prof["state"] == "Maharashtra"

    filtered = client.get("/api/beneficiaries", headers=admin_h, params={"state": "Maharashtra"}).json()
    assert filtered["total"] == 1 and filtered["items"][0]["id"] == bid

    dash = client.get("/api/dashboard/admin", headers=admin_h, params={"state": "Maharashtra"}).json()
    assert dash["kpis"]["beneficiaries"] == 1
    assert dash["states"] == ["Karnataka", "Maharashtra"]

    csv_r = client.get("/api/beneficiaries-export.csv", headers=admin_h, params={"state": "Maharashtra"})
    assert csv_r.status_code == 200
    assert "state" in csv_r.text.splitlines()[0]
    assert "Maharashtra" in csv_r.text


def test_admin_only_terminate_project(client, db):
    from app.seed import seed_local_data

    seed_local_data(db)
    admin_h = _login(client, "admin@nirmaan.local", "admin123")
    pm_h = _login(client, "pm@nirmaan.local", "pm123")
    field_h = _login(client, "field@nirmaan.local", "field123")

    proj = db.scalars(select(Project).where(Project.name == "Bengaluru North School Cohort 2025")).one()

    # PM and Field Operator cannot terminate a project
    assert client.post(f"/api/projects/{proj.id}/terminate", headers=field_h).status_code == 403
    assert client.post(f"/api/projects/{proj.id}/terminate", headers=pm_h).status_code == 403
    assert client.patch(f"/api/projects/{proj.id}", headers=pm_h, json={"status": "terminated"}).status_code == 403

    # Admin can terminate it
    r = client.post(f"/api/projects/{proj.id}/terminate", headers=admin_h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "terminated"
    # Terminating again returns 409
    assert client.post(f"/api/projects/{proj.id}/terminate", headers=admin_h).status_code == 409

