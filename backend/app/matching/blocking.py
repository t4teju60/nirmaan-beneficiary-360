"""Blocking keys (plan 8.1). A record is compared only with records sharing at least one key."""
from __future__ import annotations

from ..normalize.names import phonetic


def _ph(tok: str) -> str:
    codes = phonetic(tok)
    return codes[0] if codes else tok


def block_keys(n: dict, portal_code: str) -> list[str]:
    """Keys stored for a record."""
    keys: set[str] = set()
    for p in n.get("phones") or []:
        keys.add(f"ph:{p['value']}")
    if n.get("email"):
        keys.add(f"em:{n['email']}")
    if n.get("aadhaar"):
        keys.add(f"aa:{n['aadhaar']['hash']}")
    full = (n.get("name") or {}).get("full") or []
    by = n.get("birth_year")
    district = n.get("district")
    if full and by:
        # first and last full token, so a swapped token order still shares a key
        for tok in {full[0], full[-1]}:
            keys.add(f"nfy:{_ph(tok)}:{by}")
    if full and district:
        keys.add(f"ld:{_ph(full[-1])}:{district.lower()}")
    g = (n.get("guardian") or {}).get("full") or []
    if g and district:
        keys.add(f"gd:{_ph(g[-1])}:{district.lower()}")
    sk = (n.get("name") or {}).get("sorted_key") or ""
    if sk and n.get("dob") and n.get("dob_precision") == "exact":
        keys.add(f"sk:{sk.replace(' ', '')[:3]}:{n['dob']}")
    if n.get("portal_record_id"):
        keys.add(f"pid:{portal_code}:{n['portal_record_id']}")
    return sorted(keys)


def query_keys(n: dict, portal_code: str) -> list[str]:
    """Keys used to look up candidates: stored keys plus birth year +/- 1 variants."""
    keys = set(block_keys(n, portal_code))
    full = (n.get("name") or {}).get("full") or []
    by = n.get("birth_year")
    if full and by:
        for tok in {full[0], full[-1]}:
            for d in (-1, 1):
                keys.add(f"nfy:{_ph(tok)}:{by + d}")
    return sorted(keys)
