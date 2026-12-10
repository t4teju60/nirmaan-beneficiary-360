"""Phone, email and Aadhaar normalization."""
from __future__ import annotations

import hashlib
import re

from ..config import get_settings

FAKE_PHONES = {"1234567890", "0123456789", "9876543210", "1234512345", "9898989898", "9090909090"}
EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$")
SCI_RE = re.compile(r"^\s*[+-]?\d+(\.\d+)?[eE][+-]?\d+\s*$")


def normalize_phone(raw) -> tuple[str | None, list[str]]:
    """Returns (10-digit phone or None, warnings)."""
    if raw is None:
        return None, []
    warnings: list[str] = []
    if isinstance(raw, float):
        if raw != raw:  # NaN
            return None, []
        raw = str(int(raw)) if raw.is_integer() else str(raw)
    elif isinstance(raw, int):
        raw = str(raw)
    s = str(raw).strip()
    if not s or s.lower() in {"nan", "none", "na", "-"}:
        return None, []
    if SCI_RE.match(s):
        mantissa = s.lower().split("e")[0].replace(".", "").lstrip("+-")
        digits = str(int(float(s)))
        if len(mantissa.rstrip("0")) < len(digits.rstrip("0")) or len(mantissa) < 10:
            return None, ["phone_scientific_notation_digits_lost"]
        s = digits
    d = re.sub(r"\D", "", s)
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 13 and d.startswith("091"):
        d = d[3:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    elif len(d) > 10:
        d = d[-10:]
        warnings.append("phone_truncated_to_last_10")
    if len(d) != 10 or d[0] not in "6789":
        return None, warnings + ["phone_invalid"]
    if d in FAKE_PHONES or len(set(d)) <= 2:
        return None, warnings + ["phone_fake"]
    return d, warnings


def normalize_email(raw) -> tuple[str | None, list[str]]:
    if raw is None:
        return None, []
    s = str(raw).strip().lower()
    if not s or s in {"nan", "none", "na", "-"}:
        return None, []
    if not EMAIL_RE.match(s):
        return None, ["email_invalid"]
    return s, []


def hash_aadhaar(number: str) -> str:
    return hashlib.sha256((get_settings().aadhaar_salt + number).encode()).hexdigest()


def normalize_aadhaar(raw) -> tuple[dict | None, list[str]]:
    """Validate 12 digits; return only the salted hash and last 4. The raw value is discarded."""
    if raw is None:
        return None, []
    if isinstance(raw, float):
        if raw != raw:
            return None, []
        raw = str(int(raw))
    d = re.sub(r"\D", "", str(raw))
    if not d:
        return None, []
    if len(d) != 12:
        return None, ["aadhaar_invalid"]
    return {"hash": hash_aadhaar(d), "last4": d[-4:]}, []


def mask_phone(p: str | None) -> str | None:
    if not p:
        return p
    return p[:2] + "x" * (len(p) - 5) + p[-3:]


def mask_email(e: str | None) -> str | None:
    if not e or "@" not in e:
        return e
    user, dom = e.split("@", 1)
    return (user[:2] + "***@" + dom) if len(user) > 2 else ("***@" + dom)
