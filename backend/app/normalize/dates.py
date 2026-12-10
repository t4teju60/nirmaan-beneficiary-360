"""Date parsing tolerant of Indian spreadsheet conventions.

Day-first by default (dd/mm/yyyy, dd-mm-yy), ISO, Excel serials and real date cells, year-only and
age-only values ("15 yrs", "Age 15").
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

EXCEL_EPOCH = date(1899, 12, 30)
AGE_RE = re.compile(r"^\s*(?:age\s*[:\-]?\s*)?(\d{1,2})\s*(?:y|yr|yrs|year|years)?\.?\s*(?:old)?\s*$", re.I)
YEAR_RE = re.compile(r"^\s*(19\d{2}|20\d{2})\s*$")
NUM_DATE_RE = re.compile(r"^\s*(\d{1,4})[\/\-\.\s](\d{1,2})[\/\-\.\s](\d{2,4})\s*$")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
TEXT_DATE_RE = re.compile(r"^\s*(\d{1,2})[\s\-\/]*([a-z]{3})[a-z]*[\s\-\/,]*(\d{2,4})\s*$", re.I)


def _two_digit_year(yy: int, pivot: int | None = None) -> int:
    pivot = (date.today().year % 100) if pivot is None else pivot
    return 2000 + yy if yy <= pivot else 1900 + yy


def _mk(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date(raw) -> tuple[date | None, list[str]]:
    """Parse a calendar date. Returns (date, warnings). Year-only / ages are not dates here."""
    if raw is None:
        return None, []
    if isinstance(raw, datetime):
        return raw.date(), []
    if isinstance(raw, date):
        return raw, []
    if isinstance(raw, (int, float)):
        if raw != raw:  # NaN
            return None, []
        if 1000 < raw < 80000:  # Excel serial
            return EXCEL_EPOCH + timedelta(days=int(raw)), []
        return None, ["date_unparseable"]
    s = str(raw).strip()
    if not s or s.lower() in {"nan", "none", "na", "-", "nat"}:
        return None, []
    s = s.split("T")[0]
    if " 00:00:00" in s:
        s = s.replace(" 00:00:00", "")
    if re.fullmatch(r"\d{5}(\.0)?", s):
        return EXCEL_EPOCH + timedelta(days=int(float(s))), []
    m = NUM_DATE_RE.match(s)
    if m:
        a, b, c = m.groups()
        if len(a) == 4:  # yyyy-mm-dd
            d = _mk(int(a), int(b), int(c))
            return (d, []) if d else (None, ["date_unparseable"])
        day, mon, yr = int(a), int(b), int(c)
        if len(c) == 2:
            yr = _two_digit_year(yr)
        elif len(c) != 4:
            return None, ["date_unparseable"]
        if mon > 12 and day <= 12:  # month-first input
            d = _mk(yr, day, mon)
            return (d, ["date_month_first"]) if d else (None, ["date_unparseable"])
        d = _mk(yr, mon, day)
        return (d, []) if d else (None, ["date_unparseable"])
    m = TEXT_DATE_RE.match(s)
    if m and m.group(2).lower()[:3] in MONTHS:
        yr = int(m.group(3))
        yr = _two_digit_year(yr) if yr < 100 else yr
        d = _mk(yr, MONTHS[m.group(2).lower()[:3]], int(m.group(1)))
        return (d, []) if d else (None, ["date_unparseable"])
    return None, ["date_unparseable"]


def parse_dob(raw, reference: date | None = None) -> dict:
    """Parse a date of birth.

    Returns {dob, precision [exact|year|age_only], birth_year, age, warnings}.
    Age-only values derive an approximate birth year from the record's reference date.
    """
    out = {"dob": None, "precision": None, "birth_year": None, "age": None, "warnings": []}
    if raw is None:
        return out
    reference = reference or date.today()
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if raw != raw:
            return out
        if 0 < raw < 100:  # a bare number in a DOB column is an age
            return _age(int(raw), reference, out)
        if 1900 <= raw <= reference.year:
            out.update(precision="year", birth_year=int(raw), dob=date(int(raw), 7, 1))
            return out
    s = str(raw).strip()
    if isinstance(raw, str):
        if YEAR_RE.match(s):
            y = int(s)
            out.update(precision="year", birth_year=y, dob=date(y, 7, 1))
            return out
        m = AGE_RE.match(s)
        if m:
            return _age(int(m.group(1)), reference, out)
    d, w = parse_date(raw)
    out["warnings"] = w
    if d is None:
        if s:
            out["warnings"] = ["dob_unparseable"]
        return out
    if d > reference or d.year < 1930:
        out["warnings"] = w + ["dob_out_of_range"]
        return out
    out.update(dob=d, precision="exact", birth_year=d.year)
    return out


def _age(age: int, reference: date, out: dict) -> dict:
    if not 0 < age < 100:
        out["warnings"] = ["age_invalid"]
        return out
    by = reference.year - age - (1 if (reference.month, reference.day) < (7, 1) else 0)
    out.update(precision="age_only", age=age, birth_year=by, dob=date(by, 7, 1))
    return out


def age_on(dob: date, on: date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))
