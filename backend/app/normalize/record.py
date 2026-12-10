"""Normalize one mapped source row (canonical field -> raw value) into `normalized_json`."""
from __future__ import annotations

from datetime import date, datetime

from .contact import normalize_aadhaar, normalize_email, normalize_phone
from .dates import parse_date, parse_dob
from .misc import normalize_bool, normalize_education, normalize_gender, normalize_status, to_number
from .names import is_junk_name, name_features
from .places import (
    extract_state_from_address,
    infer_state_for_district,
    normalize_district,
    normalize_state,
    normalize_village,
    parse_address,
)

CANONICAL_FIELDS = [
    "portal_record_id", "full_name", "gender", "dob", "age", "guardian_name", "phone", "alt_phone", "guardian_phone",
    "email", "village", "district", "state", "address", "city", "education", "aadhaar", "start_date", "exit_date", "status",
    "project_name", "school_name", "attendance_pct", "annual_grade", "course", "batch", "certified", "score",
    "employer", "designation", "salary_band", "preferred_language", "consent_cross_program", "consent_contact",
]
PROGRAM_DATA_FIELDS = {
    "SA": ["school_name", "attendance_pct", "annual_grade", "education"],
    "SD": ["course", "batch", "certified", "score"],
    "IH": ["employer", "designation", "salary_band"],
}
NUMERIC = {"attendance_pct", "score"}


def _blank(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and v != v:
        return True
    return isinstance(v, str) and v.strip().lower() in {"", "nan", "none", "null", "-", "na", "n/a", "nat"}


def clean_value(v):
    if _blank(v):
        return None
    if isinstance(v, str):
        return " ".join(v.split())
    return v


def mask_aadhaar_raw(v) -> str | None:
    if _blank(v):
        return None
    digits = "".join(ch for ch in str(v) if ch.isdigit())
    return f"XXXX-XXXX-{digits[-4:]}" if len(digits) >= 4 else "XXXX"


def json_safe(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, float) and v != v:
        return None
    return v


def normalize_record(fields: dict, program_code: str, received: date | None = None) -> dict:
    """Returns {"normalized": {...}, "warnings": [...], "errors": [...]}. Never returns raw Aadhaar."""
    f = {k: clean_value(v) for k, v in fields.items()}
    warnings: list[str] = []
    errors: list[str] = []
    received = received or date.today()

    pid = f.get("portal_record_id")
    if pid is not None:
        pid = str(pid).strip().upper()
        if isinstance(fields.get("portal_record_id"), float):
            pid = str(int(fields["portal_record_id"]))
    if not pid:
        errors.append("missing_portal_record_id")

    name = name_features(f.get("full_name"))
    if not name["clean"]:
        errors.append("missing_name")
    elif is_junk_name(name["clean"]):
        errors.append("junk_or_test_name")

    start, w = parse_date(f.get("start_date"))
    warnings += [f"start_{x}" for x in w]
    exit_, w = parse_date(f.get("exit_date"))
    warnings += [f"exit_{x}" for x in w]
    ref = start or received

    dob_raw = f.get("dob")
    if dob_raw is None and f.get("age") is not None:
        dob_raw = f"{int(to_number(f['age']) or 0)} yrs" if to_number(f["age"]) else None
    dob = parse_dob(dob_raw, ref)
    warnings += dob["warnings"]
    if dob_raw is None:
        warnings.append("dob_missing")

    gender = normalize_gender(f.get("gender"))
    if f.get("gender") is not None and gender is None:
        warnings.append("gender_unrecognized")

    guardian = name_features(f.get("guardian_name")) if f.get("guardian_name") else None
    if guardian and not guardian["clean"]:
        guardian = None

    phones = []
    adult = dob["birth_year"] is not None and (ref.year - dob["birth_year"]) >= 18
    for col, role in (("phone", "self" if adult else "contact"), ("alt_phone", "alt"), ("guardian_phone", "guardian")):
        if f.get(col) is None and fields.get(col) is None:
            continue
        p, w = normalize_phone(fields.get(col) if not isinstance(fields.get(col), str) else f.get(col))
        warnings += [f"{col}:{x}" for x in w]
        if p and all(p != x["value"] for x in phones):
            phones.append({"value": p, "role": role})

    email, w = normalize_email(f.get("email"))
    warnings += w

    village = normalize_village(f.get("village"))
    district = normalize_district(f.get("district")) if f.get("district") else None
    state = normalize_state(f.get("state")) if f.get("state") else None
    if f.get("address"):
        av, ad = parse_address(f.get("address"))
        village = village or av
        district = district or ad
        state = state or extract_state_from_address(f.get("address"))
    if not district and f.get("city"):
        district = normalize_district(f.get("city"))
    if not state:
        state = infer_state_for_district(district)

    aad, w = normalize_aadhaar(fields.get("aadhaar"))
    warnings += w

    edu_label, edu_ord = normalize_education(f.get("education"))
    if f.get("education") is not None and edu_ord is None:
        warnings.append("education_unrecognized")

    status = normalize_status(f.get("status"))
    if f.get("status") is not None and status is None:
        warnings.append("status_unrecognized")
    if status is None:
        status = "completed" if exit_ else "active"

    pdata = {}
    for k in PROGRAM_DATA_FIELDS.get(program_code, []):
        v = f.get(k)
        if v is None:
            continue
        if k in NUMERIC:
            v = to_number(v)
        elif k == "certified":
            v = normalize_bool(v)
        elif k == "education":
            k, v = "class", edu_label
        pdata[k] = json_safe(v)

    if not phones and not email and program_code:
        warnings.append("no_contact")
    if guardian is None and program_code == "SA":
        warnings.append("guardian_missing")

    norm = {
        "portal_record_id": pid,
        "program": program_code,
        "name": name,
        "dob": dob["dob"].isoformat() if dob["dob"] else None,
        "dob_precision": dob["precision"],
        "birth_year": dob["birth_year"],
        "age": dob["age"],
        "gender": gender,
        "guardian": guardian,
        "phones": phones,
        "email": email,
        "village": village,
        "district": district,
        "state": state,
        "aadhaar": aad,
        "education": {"label": edu_label, "ordinal": edu_ord},
        "enrollment": {
            "status": status,
            "start_date": start.isoformat() if start else None,
            "exit_date": exit_.isoformat() if exit_ else None,
            "project_name": json_safe(f.get("project_name") or f.get("batch")),
            "program_data": pdata,
        },
        "ref_date": ref.isoformat(),
        "preferred_language": (str(f["preferred_language"]).lower()[:2] if f.get("preferred_language") else None),
        "consent_cross_program": normalize_bool(f.get("consent_cross_program")),
        "consent_contact": normalize_bool(f.get("consent_contact")),
    }
    return {"normalized": norm, "warnings": warnings, "errors": errors}
