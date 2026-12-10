"""Gender, education level, enrollment status and boolean normalization."""
from __future__ import annotations

import re

GENDER = {
    "m": "M", "male": "M", "boy": "M", "man": "M", "gents": "M",
    "f": "F", "female": "F", "girl": "F", "woman": "F", "ladies": "F",
    "o": "O", "other": "O", "others": "O", "t": "O", "transgender": "O", "tg": "O", "third gender": "O",
}


def normalize_gender(raw) -> str | None:
    if raw is None:
        return None
    s = re.sub(r"[^a-z ]", "", str(raw).strip().lower())
    return GENDER.get(s)


# ordinal scale: Class 1..12 -> 1..12, ITI -> 11, Diploma -> 13, Graduate -> 15, Post-graduate -> 16
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12}
_EDU_PATTERNS: list[tuple[re.Pattern, str, int]] = [
    (re.compile(r"\b(m\.?\s?com|m\.?\s?a|mba|m\.?\s?sc|mca|m\.?\s?tech|post[\s\-]?grad\w*|pg|m\.?\s?e)\b"), "Post-graduate", 16),
    (re.compile(r"\b(b\.?\s?com|b\.?\s?a|b\.?\s?sc|bca|bba|b\.?\s?e|b\.?\s?tech|graduate|graduation|degree|bsw)\b"), "Graduate", 15),
    (re.compile(r"\bdiploma\b"), "Diploma", 13),
    (re.compile(r"\biti\b"), "ITI", 11),
    (re.compile(r"\b(ii|2nd|second)\s*puc\b|\b12(th)?\b|\bhsc\b|\bpuc\b|\bplus\s*two\b|\binter(mediate)?\b"), "Class 12", 12),
    (re.compile(r"\b(i|1st|first)\s*puc\b|\b11(th)?\b"), "Class 11", 11),
    (re.compile(r"\bsslc\b|\b10(th)?\b|\bssc\b|\bmatric\w*\b"), "Class 10", 10),
]


def normalize_education(raw) -> tuple[str | None, int | None]:
    if raw is None:
        return None, None
    if isinstance(raw, (int, float)):
        if raw != raw:
            return None, None
        n = int(raw)
        return (f"Class {n}", n) if 1 <= n <= 12 else (None, None)
    s = str(raw).strip().lower()
    if not s or s in {"nan", "none", "na", "-"}:
        return None, None
    s_clean = re.sub(r"[()]", " ", s)
    # i puc must be tested before the generic "puc" pattern
    if re.search(r"\b(i|1st|first)\s*puc\b", s_clean) and not re.search(r"\b(ii|2nd)\s*puc\b", s_clean):
        return "Class 11", 11
    for rx, label, ordv in _EDU_PATTERNS:
        if rx.search(s_clean):
            return label, ordv
    m = re.search(r"(?:class|std|standard|grade)?\s*(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:std|standard|class|pass(ed)?)?", s_clean)
    if m and m.group(1):
        n = int(m.group(1))
        if 1 <= n <= 12:
            return f"Class {n}", n
    toks = re.sub(r"[^a-z ]", " ", s_clean).split()
    for t in toks:
        if t in ROMAN and (len(toks) <= 2):
            n = ROMAN[t]
            return f"Class {n}", n
    return None, None


STATUS = {
    "active": "active", "studying": "active", "ongoing": "active", "enrolled": "active", "in progress": "active",
    "continuing": "active", "employed": "active", "working": "active", "current": "active",
    "completed": "completed", "passed out": "completed", "passed": "completed", "graduated": "completed",
    "retained 12m": "completed", "retained": "completed", "certified": "completed", "complete": "completed",
    "dropout": "dropped_out", "dropped": "dropped_out", "dropped out": "dropped_out", "dropped_out": "dropped_out",
    "left": "dropped_out", "discontinued": "dropped_out", "terminated": "dropped_out", "resigned": "dropped_out",
    "on hold": "on_hold", "on_hold": "on_hold", "paused": "on_hold", "deferred": "on_hold",
}


def normalize_status(raw) -> str | None:
    if raw is None:
        return None
    s = " ".join(str(raw).strip().lower().replace("-", " ").split())
    return STATUS.get(s)


def normalize_bool(raw) -> bool | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    s = str(raw).strip().lower()
    if s in {"y", "yes", "true", "1", "certified"}:
        return True
    if s in {"n", "no", "false", "0", "not certified"}:
        return False
    return None


def to_number(raw) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return None if raw != raw else float(raw)
    s = re.sub(r"[^\d.\-]", "", str(raw))
    try:
        return float(s) if s else None
    except ValueError:
        return None
