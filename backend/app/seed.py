"""Reference data: portals, programs, eligibility rules, message templates, admin user."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .logs import log_app
from .models import (
    AppUser,
    Beneficiary,
    ColumnMapping,
    EligibilityRule,
    Enrollment,
    IdentityLink,
    MergeRequest,
    MessageTemplate,
    Milestone,
    Portal,
    Program,
    Project,
    ProjectAssignment,
    StateAlias,
)
from .normalize.dates import parse_dob
from .normalize.names import name_features
from .normalize.places import _STATE_ALIASES
from .security import hash_api_key, hash_password

F = lambda name, label, type_="text", required=False, **kw: {  # noqa: E731
    "name": name,
    "label": label,
    "type": type_,
    "required": required,
    **kw,
}

PORTALS = [
    {
        "code": "SCHOOL",
        "name": "School Portal",
        "id_prefix": "SCH-",
        "field_schema": {
            "id_label": "Student ID",
            "id_pattern": r"^SCH-\d{6}$",
            "fields": [
                F("portal_record_id", "Student ID", required=True),
                F("full_name", "Student Name", required=True),
                F("gender", "Gender (M/F)", "select", options=["M", "F", "Other"]),
                F("dob", "DOB", "date"),
                F("education", "Class"),
                F("school_name", "School Name"),
                F("guardian_name", "Father/Guardian Name"),
                F("village", "Village"),
                F("district", "District"),
                F("state", "State"),
                F("guardian_phone", "Guardian Mobile", "phone"),
                F("attendance_pct", "Attendance %", "number"),
                F("annual_grade", "Annual Grade"),
                F("start_date", "Admission Date", "date"),
                F("status", "Programme Status", "select", options=["active", "completed", "dropped_out", "on_hold"]),
                F("exit_date", "Exit Date", "date"),
                F("project_name", "Academic Year / Project"),
            ],
        },
    },
    {
        "code": "SKILLS",
        "name": "Skills Portal",
        "id_prefix": "SKL",
        "field_schema": {
            "id_label": "Candidate ID",
            "id_pattern": r"^SKL\d{5}$",
            "fields": [
                F("portal_record_id", "Candidate ID", required=True),
                F("full_name", "Full Name", required=True),
                F("gender", "Sex", "select", options=["Male", "Female", "Other"]),
                F("dob", "Date of Birth", "date"),
                F("phone", "Mobile", "phone"),
                F("email", "Email", "email"),
                F("education", "Qualification"),
                F("course", "Course"),
                F("batch", "Batch"),
                F("certified", "Certified (Y/N)", "select", options=["Y", "N"]),
                F("score", "Score", "number"),
                F("address", "Address"),
                F("state", "State"),
                F("aadhaar", "Aadhaar", "aadhaar"),
                F("guardian_name", "Guardian Name (under 18)"),
                F("start_date", "Batch Start", "date"),
                F("exit_date", "Batch End", "date"),
                F("status", "Status", "select", options=["active", "completed", "dropped_out", "on_hold"]),
            ],
        },
    },
    {
        "code": "HIRING",
        "name": "Hiring Portal",
        "id_prefix": "IH-",
        "field_schema": {
            "id_label": "Applicant Ref",
            "id_pattern": r"^IH-\d{4}-\d{4}$",
            "fields": [
                F("portal_record_id", "Applicant Ref", required=True),
                F("full_name", "Name", required=True),
                F("age", "Age", "number"),
                F("gender", "Gender", "select", options=["Male", "Female", "Other"]),
                F("phone", "Phone 1", "phone"),
                F("alt_phone", "Phone 2", "phone"),
                F("email", "Email", "email"),
                F("education", "Highest Education"),
                F("employer", "Employer"),
                F("designation", "Designation"),
                F("salary_band", "Salary Band"),
                F("start_date", "Date of Joining", "date"),
                F("city", "City"),
                F("state", "State"),
                F("status", "Retention Status", "select", options=["active", "completed", "dropped_out", "on_hold"]),
                F("exit_date", "Exit Date", "date"),
            ],
        },
    },
    {
        # People entered by hand who are not (yet) in any program portal. No program is attached, so a
        # record here adds identity details only; it still goes through matching like any other record.
        "code": "DIRECT",
        "name": "Direct entry",
        "id_prefix": "MAN-",
        "field_schema": {
            "id_label": "Reference (optional)",
            "fields": [
                F("portal_record_id", "Reference (optional)"),
                F("full_name", "Full name", required=True),
                F("gender", "Gender", "select", options=["Male", "Female", "Other"]),
                F("dob", "Date of birth", "date"),
                F("phone", "Mobile", "phone"),
                F("email", "Email", "email"),
                F("guardian_name", "Guardian name"),
                F("guardian_phone", "Guardian mobile", "phone"),
                F("education", "Education"),
                F("village", "Village / town"),
                F("district", "District"),
                F("state", "State"),
                F("aadhaar", "Aadhaar", "aadhaar"),
            ],
        },
    },
]

PROGRAMS = [
    ("SA", "School Adoption", 1, "SCHOOL", "In-school support for students in adopted government schools."),
    ("SD", "Skill Development", 2, "SKILLS", "Vocational skilling courses with certification."),
    ("IH", "Impact Hiring", 3, "HIRING", "Placement into jobs with partner employers."),
]

RULES = [
    {
        "name": "School Adoption -> Skill Development",
        "from": "SA",
        "to": "SD",
        "rule": {
            "all": [
                {"field": "age", "op": ">=", "value": 16},
                {"field": "education_ordinal", "op": ">=", "value": 10},
                {"field": "current_enrollment.status", "op": "in", "value": ["completed", "dropped_out"]},
                {"field": "has_enrollment_in", "op": "not", "value": "SD"},
            ]
        },
    },
    {
        "name": "Skill Development -> Impact Hiring",
        "from": "SD",
        "to": "IH",
        "rule": {
            "all": [
                {"field": "current_enrollment.status", "op": "==", "value": "completed"},
                {"field": "current_enrollment.program_data.certified", "op": "==", "value": True},
                {"field": "age", "op": ">=", "value": 18},
                {"field": "has_enrollment_in", "op": "not", "value": "IH"},
            ]
        },
    },
    {
        "name": "School Adoption -> Impact Hiring (direct)",
        "from": "SA",
        "to": "IH",
        "rule": {
            "all": [
                {"field": "age", "op": ">=", "value": 18},
                {"field": "education_ordinal", "op": ">=", "value": 12},
                {"field": "current_enrollment.status", "op": "in", "value": ["completed", "dropped_out"]},
                {"field": "has_enrollment_in", "op": "not", "value": "SD"},
                {"field": "has_enrollment_in", "op": "not", "value": "IH"},
            ]
        },
    },
]

# template code -> language -> (subject, body)
TEMPLATES: dict[str, dict[str, tuple[str, str]]] = {
    "eligible_next_stage": {
        "en": (
            "You may be eligible for {{program_name}}",
            "Dear {{name}}, based on your journey with Nirmaan you may be eligible for {{program_name}}. "
            "Apply here: {{apply_link}} or call {{contact_phone}}.",
        ),
        "hi": (
            "आप {{program_name}} के लिए पात्र हो सकते हैं",
            "प्रिय {{name}}, निर्माण के साथ आपकी यात्रा के आधार पर आप {{program_name}} के लिए पात्र हो सकते हैं। "
            "आवेदन करें: {{apply_link}} या {{contact_phone}} पर कॉल करें।",
        ),
        "kn": (
            "ನೀವು {{program_name}} ಗೆ ಅರ್ಹರಾಗಿರಬಹುದು",
            "ಪ್ರಿಯ {{name}}, ನಿರ್ಮಾಣ್ ಜೊತೆಗಿನ ನಿಮ್ಮ ಪ್ರಯಾಣದ ಆಧಾರದ ಮೇಲೆ ನೀವು {{program_name}} ಗೆ ಅರ್ಹರಾಗಿರಬಹುದು. "
            "ಅರ್ಜಿ ಸಲ್ಲಿಸಿ: {{apply_link}} ಅಥವಾ {{contact_phone}} ಗೆ ಕರೆ ಮಾಡಿ.",
        ),
    },
    "application_window": {
        "en": (
            "Applications open for {{program_name}}",
            "Dear {{name}}, applications for {{program_name}} are now open. Apply at {{apply_link}}. Help: {{contact_phone}}.",
        ),
        "hi": (
            "{{program_name}} के लिए आवेदन शुरू",
            "प्रिय {{name}}, {{program_name}} के लिए आवेदन अब शुरू हो गए हैं। {{apply_link}} पर आवेदन करें। सहायता: {{contact_phone}}।",
        ),
        "kn": (
            "{{program_name}} ಗೆ ಅರ್ಜಿಗಳು ಪ್ರಾರಂಭ",
            "ಪ್ರಿಯ {{name}}, {{program_name}} ಗೆ ಅರ್ಜಿಗಳು ಈಗ ಪ್ರಾರಂಭವಾಗಿವೆ. {{apply_link}} ನಲ್ಲಿ ಅರ್ಜಿ ಸಲ್ಲಿಸಿ. ಸಹಾಯ: {{contact_phone}}.",
        ),
    },
    "reminder": {
        "en": (
            "Reminder: {{program_name}}",
            "Dear {{name}}, this is a reminder about {{program_name}}. Apply at {{apply_link}} or call {{contact_phone}}.",
        ),
        "hi": (
            "अनुस्मारक: {{program_name}}",
            "प्रिय {{name}}, यह {{program_name}} के बारे में एक अनुस्मारक है। {{apply_link}} पर आवेदन करें या {{contact_phone}} पर कॉल करें।",
        ),
        "kn": (
            "ಜ್ಞಾಪನೆ: {{program_name}}",
            "ಪ್ರಿಯ {{name}}, ಇದು {{program_name}} ಕುರಿತು ಜ್ಞಾಪನೆ. {{apply_link}} ನಲ್ಲಿ ಅರ್ಜಿ ಸಲ್ಲಿಸಿ ಅಥವಾ {{contact_phone}} ಗೆ ಕರೆ ಮಾಡಿ.",
        ),
    },
    "completion_congrats": {
        "en": (
            "Congratulations on completing {{program_name}}",
            "Dear {{name}}, congratulations on completing {{program_name}}! We are proud of you. Call {{contact_phone}} to hear about next steps.",
        ),
        "hi": (
            "{{program_name}} पूरा करने पर बधाई",
            "प्रिय {{name}}, {{program_name}} पूरा करने पर बधाई! हमें आप पर गर्व है। अगले कदमों के लिए {{contact_phone}} पर कॉल करें।",
        ),
        "kn": (
            "{{program_name}} ಪೂರ್ಣಗೊಳಿಸಿದ್ದಕ್ಕೆ ಅಭಿನಂದನೆಗಳು",
            "ಪ್ರಿಯ {{name}}, {{program_name}} ಪೂರ್ಣಗೊಳಿಸಿದ್ದಕ್ಕೆ ಅಭಿನಂದನೆಗಳು! ಮುಂದಿನ ಹಂತಗಳಿಗಾಗಿ {{contact_phone}} ಗೆ ಕರೆ ಮಾಡಿ.",
        ),
    },
}
TEMPLATE_VARIABLES = ["name", "program_name", "guardian_name", "apply_link", "contact_phone"]
CHANNELS = ["sms", "whatsapp", "email"]

DEFAULT_MAPPINGS = {
    "SCHOOL": {
        "Student ID": "portal_record_id",
        "Student Name": "full_name",
        "Gender (M/F)": "gender",
        "DOB": "dob",
        "Class": "education",
        "School Name": "school_name",
        "Father/Guardian Name": "guardian_name",
        "Village": "village",
        "District": "district",
        "State": "state",
        "Guardian Mobile": "guardian_phone",
        "Attendance %": "attendance_pct",
        "Annual Grade": "annual_grade",
        "Admission Date": "start_date",
        "Programme Status": "status",
        "Exit Date": "exit_date",
        "Academic Year": "project_name",
    },
    "SKILLS": {
        "Candidate ID": "portal_record_id",
        "Full Name": "full_name",
        "Sex": "gender",
        "Date of Birth": "dob",
        "Mobile": "phone",
        "Email": "email",
        "Qualification": "education",
        "Course": "course",
        "Batch": "batch",
        "Certified (Y/N)": "certified",
        "Score": "score",
        "Address": "address",
        "Aadhaar": "aadhaar",
        "Guardian Name": "guardian_name",
        "Batch Start": "start_date",
        "Batch End": "exit_date",
        "Status": "status",
    },
    "HIRING": {
        "Applicant Ref": "portal_record_id",
        "Name": "full_name",
        "Age": "age",
        "Gender": "gender",
        "Phone 1": "phone",
        "Phone 2": "alt_phone",
        "Email": "email",
        "Highest Education": "education",
        "Employer": "employer",
        "Designation": "designation",
        "Salary Band": "salary_band",
        "Date of Joining": "start_date",
        "City": "city",
        "Retention Status": "status",
        "Exit Date": "exit_date",
    },
}


def _api_keys() -> dict[str, str]:
    out = {}
    for part in get_settings().portal_api_keys.split(","):
        if ":" in part:
            code, key = part.split(":", 1)
            out[code.strip().upper()] = key.strip()
    return out


def seed_reference(db: Session) -> None:
    """Idempotent: inserts anything missing, never overwrites admin edits."""
    s = get_settings()
    keys = _api_keys()
    portals: dict[str, Portal] = {}
    for p in PORTALS:
        row = db.query(Portal).filter_by(code=p["code"]).one_or_none()
        if row is None:
            row = Portal(**p)
            db.add(row)
        if p["code"] in keys and not row.api_key_hash:
            row.api_key_hash = hash_api_key(keys[p["code"]])
        portals[p["code"]] = row
    db.flush()

    programs: dict[str, Program] = {}
    for code, name, order, portal_code, desc in PROGRAMS:
        row = db.query(Program).filter_by(code=code).one_or_none()
        if row is None:
            row = Program(code=code, name=name, stage_order=order, portal_id=portals[portal_code].id, description=desc)
            db.add(row)
        programs[code] = row
    db.flush()

    if db.query(EligibilityRule).count() == 0:
        for r in RULES:
            db.add(
                EligibilityRule(
                    name=r["name"],
                    from_program_id=programs[r["from"]].id if r["from"] else None,
                    to_program_id=programs[r["to"]].id,
                    rule_json=r["rule"],
                    active=True,
                    version=1,
                )
            )

    for code, langs in TEMPLATES.items():
        for lang, (subject, body) in langs.items():
            for ch in CHANNELS:
                exists = db.query(MessageTemplate).filter_by(code=code, channel=ch, language=lang).one_or_none()
                if exists is None:
                    db.add(
                        MessageTemplate(
                            code=code,
                            channel=ch,
                            language=lang,
                            subject=subject if ch == "email" else "",
                            body=body,
                            variables=TEMPLATE_VARIABLES,
                        )
                    )

    for code, mapping in DEFAULT_MAPPINGS.items():
        pid = portals[code].id
        if db.query(ColumnMapping).filter_by(portal_id=pid, name="default").one_or_none() is None:
            db.add(ColumnMapping(portal_id=pid, name="default", mapping_json=mapping))

    existing_aliases = {a for (a,) in db.query(StateAlias.alias).all()}
    for alias, canonical in _STATE_ALIASES.items():
        if alias not in existing_aliases:
            db.add(StateAlias(alias=alias, canonical_state=canonical))

    test_users = [
        (s.admin_email.lower(), "System Admin", s.admin_password, "admin"),
        (s.pm_email.lower(), "Priya Manager", s.pm_password, "project_manager"),
        (s.field_email.lower(), "Ravi Field", s.field_password, "field_operator"),
    ]
    for u_email, u_name, u_pw, u_role in test_users:
        user = db.query(AppUser).filter_by(email=u_email).one_or_none()
        if user is None:
            db.add(AppUser(name=u_name, email=u_email, password_hash=hash_password(u_pw), role=u_role))
        elif not user.name:
            user.name = u_name
    db.commit()

    from .geo_view import ensure_geo_view

    ensure_geo_view(db)


def seed_local_data(db: Session) -> dict:
    """Idempotent local-testing seed: 3 users, sample projects, assignments, beneficiaries, and a pending merge request."""
    from datetime import date, timedelta

    seed_reference(db)
    s = get_settings()
    admin = db.query(AppUser).filter_by(email=s.admin_email.lower()).one()
    pm = db.query(AppUser).filter_by(email=s.pm_email.lower()).one()
    field = db.query(AppUser).filter_by(email=s.field_email.lower()).one()

    if db.query(Project).count() > 0:
        return {"seeded": False, "reason": "projects already exist (existing data preserved)"}

    progs = {p.code: p for p in db.scalars(select(Program))}
    p_school = Project(
        program_id=progs["SA"].id,
        name="Bengaluru North School Cohort 2025",
        centre="Bengaluru North",
        cohort="2025-A",
        status="active",
        created_by=pm.id,
    )
    p_skills = Project(
        program_id=progs["SD"].id,
        name="Mysuru Retail Skilling Batch 1",
        centre="Mysuru",
        cohort="Batch-01",
        status="active",
        created_by=pm.id,
    )
    p_hiring = Project(
        program_id=progs["IH"].id,
        name="Bengaluru Impact Hiring Drive",
        centre="Bengaluru",
        cohort="Q2-2025",
        status="active",
        created_by=admin.id,
    )
    db.add_all([p_school, p_skills, p_hiring])
    db.flush()

    db.add_all([
        ProjectAssignment(project_id=p_school.id, user_id=pm.id, role="project_manager", assigned_by=admin.id),
        ProjectAssignment(project_id=p_skills.id, user_id=pm.id, role="project_manager", assigned_by=admin.id),
        ProjectAssignment(project_id=p_school.id, user_id=field.id, role="field_operator", assigned_by=pm.id),
    ])
    db.flush()

    today = date.today()
    samples = [
        {
            "full_name": "Asha Kumari",
            "gender": "F",
            "dob": "2007-04-12",
            "phone": "9845011101",
            "district": "Bengaluru North",
            "state": "Karnataka",
            "education_level": "Class 10",
            "education_ordinal": 10,
            "project": p_school,
            "program": progs["SA"],
            "status": "completed",
            "start_date": today - timedelta(days=365),
            "end_date": today - timedelta(days=30),
            "source_db": "school_portal",
            "source_id": "SCH-900001",
            "created_by": field.id,
        },
        {
            "full_name": "Kiran Gowda",
            "gender": "M",
            "dob": "2006-08-21",
            "phone": "9845011102",
            "district": "Bengaluru North",
            "state": "Karnataka",
            "education_level": "Class 9",
            "education_ordinal": 9,
            "project": p_school,
            "program": progs["SA"],
            "status": "dropped_out",
            "start_date": today - timedelta(days=240),
            "end_date": today - timedelta(days=15),
            "source_db": "school_portal",
            "source_id": "SCH-900002",
            "created_by": field.id,
        },
        {
            "full_name": "Meena Nair",
            "gender": "F",
            "dob": "2004-02-14",
            "phone": "9845011103",
            "district": "Mysuru",
            "state": "Karnataka",
            "education_level": "Class 12",
            "education_ordinal": 12,
            "project": p_skills,
            "program": progs["SD"],
            "status": "active",
            "start_date": today - timedelta(days=60),
            "end_date": None,
            "source_db": "skills_portal",
            "source_id": "SKL90003",
            "created_by": pm.id,
        },
        {
            "full_name": "Asha K",
            "gender": "F",
            "dob": "2007-04-12",
            "phone": "9845011101",
            "district": "Mysuru",
            "state": "Karnataka",
            "education_level": "Class 10",
            "education_ordinal": 10,
            "project": p_skills,
            "program": progs["SD"],
            "status": "active",
            "start_date": today - timedelta(days=5),
            "end_date": None,
            "source_db": "skills_portal",
            "source_id": "SKL90004",
            "created_by": field.id,
        },
        {
            "full_name": "Vikram Rao",
            "gender": "M",
            "dob": "2002-11-03",
            "phone": "9845011105",
            "district": "Bengaluru",
            "state": "Karnataka",
            "education_level": "Graduate",
            "education_ordinal": 15,
            "project": p_hiring,
            "program": progs["IH"],
            "status": "active",
            "start_date": today - timedelta(days=20),
            "end_date": None,
            "source_db": "hiring_portal",
            "source_id": "IH-2025-9005",
            "created_by": admin.id,
        },
    ]

    created_bens: list[Beneficiary] = []
    for idx, item in enumerate(samples, start=1):
        dob_info = parse_dob(item["dob"])
        dob_val, dob_prec = dob_info["dob"], dob_info["precision"]
        nf = name_features(item["full_name"])
        ben = Beneficiary(
            nirmaan_id=f"TMP-SEED-{idx}",
            full_name=item["full_name"],
            name_key=nf["sorted_key"],
            dob=dob_val,
            dob_precision=dob_prec,
            gender=item["gender"],
            primary_phone=item["phone"],
            district=item["district"],
            state=item.get("state"),
            education_level=item["education_level"],
            education_ordinal=item["education_ordinal"],
            created_by=item["created_by"],
        )
        db.add(ben)
        db.flush()
        ben.nirmaan_id = f"NOP-{ben.id:06d}"
        db.add(
            IdentityLink(
                canonical_beneficiary_id=ben.id,
                source_db=item["source_db"],
                source_table="beneficiaries",
                source_id=item["source_id"],
                match_score=1.0,
            )
        )
        enr = Enrollment(
            beneficiary_id=ben.id,
            program_id=item["program"].id,
            project_id=item["project"].id,
            project_name=item["project"].name,
            status=item["status"],
            start_date=item["start_date"],
            exit_date=item["end_date"],
            end_date=item["end_date"],
            source_db=item["source_db"],
            source_id=item["source_id"],
        )
        db.add(enr)
        db.flush()
        db.add(
            Milestone(
                enrollment_id=enr.id,
                event_type="enrolled" if item["status"] == "active" else item["status"],
                event_date=item["end_date"] or item["start_date"],
                notes=f"Seeded {item['status']} in {item['project'].name}",
            )
        )
        created_bens.append(ben)

    # Pending merge request between Asha Kumari (id 0) and Asha K (id 3)
    b1, b2 = created_bens[0], created_bens[3]
    db.add(
        MergeRequest(
            primary_beneficiary_id=b1.id,
            duplicate_beneficiary_id=b2.id,
            match_score=0.95,
            reason="Exact phone and DOB match",
            status="pending",
            requested_by=field.id,
        )
    )
    log_app(db, admin, "seed", "projects", None, None, {"projects_created": 3, "beneficiaries_created": len(created_bens)})
    db.commit()
    return {"seeded": True, "projects": 3, "beneficiaries": len(created_bens), "merge_requests": 1}
