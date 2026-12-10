"""Pair scoring (plan 8.2, 8.3): weighted evidence with an explanation for every contribution."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler, Levenshtein

from ..normalize.places import same_village


@dataclass
class PairScore:
    score: float = 0.0
    evidence: list[dict] = field(default_factory=list)
    corroborated: bool = False  # at least one independent signal besides the name
    hard_conflict: bool = False
    household_guard: bool = False
    name_sim: float = 0.0

    def add(self, signal: str, weight: float, value_a=None, value_b=None, note: str | None = None) -> None:
        self.score += weight
        e = {"signal": signal, "value_a": value_a, "value_b": value_b, "weight": round(weight, 2)}
        if note:
            e["note"] = note
        self.evidence.append(e)


# ------------------------------------------------------------------ name similarity


def _phonetic_overlap(a: dict, b: dict) -> float:
    pa, pb = a.get("phonetic") or [], b.get("phonetic") or []
    if not pa or not pb:
        return 0.0
    used = set()
    hits = 0
    for ca in pa:
        for j, cb in enumerate(pb):
            if j not in used and set(ca) & set(cb):
                used.add(j)
                hits += 1
                break
    return hits / max(len(pa), len(pb))


def name_similarity(a: dict | None, b: dict | None) -> float:
    """max(Jaro-Winkler on sorted-token keys, token-set ratio, phonetic-token overlap)."""
    if not a or not b or not a.get("canon") or not b.get("canon"):
        return 0.0
    ka, kb = a["sorted_key"], b["sorted_key"]
    if ka == kb:
        return 1.0
    jw = JaroWinkler.similarity(ka, kb)
    ts = fuzz.token_set_ratio(" ".join(a["canon"]), " ".join(b["canon"])) / 100.0
    # token_set_ratio returns 1.0 whenever one name is a subset of the other; a bare initial is not enough
    if ts == 1.0 and (not a.get("full") or not b.get("full")):
        ts = 0.75
    return max(jw, ts, _phonetic_overlap(a, b))


def _tok_sim(x: str, y: str) -> float:
    if x == y:
        return 1.0
    if len(x) == 1 or len(y) == 1:
        return 1.0 if x[0] == y[0] else 0.0
    return JaroWinkler.similarity(x, y)


def leftover_tokens(a: dict, b: dict) -> tuple[list[str], list[str]]:
    """Tokens of each name not matched (>= 0.9) by a token of the other name."""
    ta, tb = list(a.get("canon") or []), list(b.get("canon") or [])
    la, lb = [], list(tb)
    for x in ta:
        best, bi = 0.0, -1
        for i, y in enumerate(lb):
            if len(x) > 1 and len(y) > 1:
                s = _tok_sim(x, y)
            elif len(x) == 1 and len(y) == 1:
                s = 1.0 if x == y else 0.0
            else:
                continue  # initials are reconciled separately
            if s > best:
                best, bi = s, i
        if best >= 0.9:
            lb.pop(bi)
        else:
            la.append(x)
    return la, lb


def first_name_similarity(a: dict, b: dict) -> float:
    """How similar the *distinguishing* parts of two names are (shared family tokens removed).

    Siblings 'Ravi Gowda' / 'Suresh Gowda' -> low; 'Ravi Gowda' / 'Gowda Ravi' or 'Ravi G' -> 1.0.
    """
    la, lb = leftover_tokens(a, b)
    if not la or not lb:
        return 1.0
    best = 0.0
    for x in la:
        for y in lb:
            if len(x) == 1 or len(y) == 1:
                s = 1.0 if x[0] == y[0] else 0.0
            else:  # edit-distance similarity: stricter than Jaro-Winkler for short given names
                s = Levenshtein.normalized_similarity(x, y)
            best = max(best, s)
    return best


def initials_agree(a: dict, b: dict) -> bool:
    """One side has initials that agree with full tokens on the other (K Ravi ~ Ravi Kumar)."""
    for x, y in ((a, b), (b, a)):
        if not x.get("initials"):
            continue
        lx, ly = leftover_tokens(x, y)
        if len(x.get("full") or []) == 0 or len(lx) == len(x.get("canon") or []):
            continue  # nothing in common besides initials
        inits = [t for t in lx if len(t) == 1]
        fulls = [t for t in lx if len(t) > 1]
        rest_y = [t for t in ly if len(t) > 1]
        if not inits or fulls:
            continue
        pool = list(rest_y)
        ok = True
        for i in inits:
            hit = next((t for t in pool if t[0] == i), None)
            if hit is None:
                ok = False
                break
            pool.remove(hit)
        if ok:
            return True
    return False


# ------------------------------------------------------------------ helpers


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def _phones(n: dict) -> set[str]:
    return {p["value"] for p in n.get("phones") or []}


def _bucket(sim: float, w: dict) -> tuple[str, float]:
    if sim >= 0.95:
        return "name_ge_095", w["name_ge_095"]
    if sim >= 0.85:
        return "name_085_095", w["name_085_095"]
    if sim >= 0.70:
        return "name_070_085", w["name_070_085"]
    return "name_lt_070", w["name_lt_070"]


def _dob_signal(a: dict, b: dict, w: dict) -> tuple[str, float] | None:
    pa, pb = a.get("dob_precision"), b.get("dob_precision")
    if not pa or not pb:
        return None
    ya, yb = a.get("birth_year"), b.get("birth_year")
    if pa == "exact" and pb == "exact":
        da, db = _d(a["dob"]), _d(b["dob"])
        if da == db:
            return "dob_exact", w["dob_exact"]
        if da.year == db.year and da.day == db.month and da.month == db.day:
            return "dob_day_month_swapped", w["dob_day_month_swapped"]
        if abs(da.year - db.year) == 1 and (da.month, da.day) == (db.month, db.day):
            return "dob_year_typo", w["dob_year_typo"]
        if (da.year, da.month) == (db.year, db.month):
            return "dob_same_year", w["dob_same_year"]  # only the day differs
        return "dob_conflict", w["dob_conflict"]  # two full dates that disagree
    if "age_only" in (pa, pb):
        diff = abs(ya - yb)
        if diff <= 1:
            return "age_consistent", w["age_consistent"]
        if diff >= 3:
            return "age_conflict", w["age_conflict"]
        return None
    # year precision on at least one side
    if ya == yb:
        return "dob_same_year", w["dob_same_year"]
    if abs(ya - yb) == 1:
        return "dob_year_within_1", w["dob_year_within_1"]
    return "dob_conflict", w["dob_conflict"]


def _implausible(a: dict, b: dict, min_age: dict) -> str | None:
    """Enrollment of one record starts before the other record's person was old enough."""
    for x, y in ((a, b), (b, a)):
        by = x.get("birth_year")
        st = _d((y.get("enrollment") or {}).get("start_date"))
        prog = y.get("program")
        if by and st and prog in min_age:
            if st.year - by < min_age[prog] - 1:
                return f"{prog} start {st.isoformat()} but born ~{by}"
    return None


# ------------------------------------------------------------------ main


def score_pair(a: dict, b: dict, cfg: dict, portal_a: str | None = None, portal_b: str | None = None,
               name_freq=None) -> PairScore:
    """Score two normalized records. `name_freq(sorted_key) -> int` down-weights very common names."""
    w = cfg["weights"]
    g = cfg["guards"]
    r = PairScore()
    corro: list[str] = []

    # identifiers
    if portal_a and portal_a == portal_b and a.get("portal_record_id") and a.get("portal_record_id") == b.get("portal_record_id"):
        r.add("portal_id_equal", w["portal_id_equal"], a["portal_record_id"], b["portal_record_id"])
        corro.append("portal_id")
    aa, ab = a.get("aadhaar"), b.get("aadhaar")
    if aa and ab:
        if aa["hash"] == ab["hash"]:
            r.add("aadhaar_equal", w["aadhaar_equal"], "xxxx" + aa["last4"], "xxxx" + ab["last4"])
            corro.append("aadhaar")
        else:
            r.add("aadhaar_conflict", w["aadhaar_conflict"], "xxxx" + aa["last4"], "xxxx" + ab["last4"])
            r.hard_conflict = True
    if a.get("email") and a.get("email") == b.get("email"):
        r.add("email_equal", w["email_equal"], a["email"], b["email"])
        corro.append("email")
    shared_phone = _phones(a) & _phones(b)
    if shared_phone:
        ph = sorted(shared_phone)[0]
        r.add("phone_equal", w["phone_equal"], ph, ph)
        corro.append("phone")

    # name
    na, nb = a.get("name") or {}, b.get("name") or {}
    sim = name_similarity(na, nb)
    r.name_sim = sim
    sig, wt = _bucket(sim, w)
    r.add(sig, wt, na.get("display"), nb.get("display"), note=f"similarity {sim:.2f}")
    if wt > 0 and name_freq is not None:
        freq = max(name_freq(na.get("sorted_key") or ""), name_freq(nb.get("sorted_key") or ""))
        f = cfg.get("name_frequency", {})
        if freq > f.get("min_records", 3):
            import math

            adj = min(f.get("max_penalty", 2.5), f.get("per_doubling", 0.8) * math.log2(freq / f.get("min_records", 3)))
            adj = min(adj, wt)
            if adj >= 0.05:
                r.add("name_common", -round(adj, 2), na.get("display"), nb.get("display"),
                      note=f"common name: {freq} records share this name key")
    if initials_agree(na, nb):
        r.add("name_initials", w["name_initials"], na.get("display"), nb.get("display"))

    # dob / age
    dob_sig = _dob_signal(a, b, w)
    if dob_sig:
        s, wt = dob_sig
        va = a.get("dob") if a.get("dob_precision") == "exact" else (
            f"age {a.get('age')}" if a.get("dob_precision") == "age_only" else str(a.get("birth_year")))
        vb = b.get("dob") if b.get("dob_precision") == "exact" else (
            f"age {b.get('age')}" if b.get("dob_precision") == "age_only" else str(b.get("birth_year")))
        r.add(s, wt, va, vb)
        if s in ("dob_exact", "dob_day_month_swapped", "dob_year_typo"):
            corro.append("dob")
    dob_conflict = bool(dob_sig and dob_sig[0] in ("dob_conflict", "age_conflict"))

    # guardian
    ga, gb = a.get("guardian"), b.get("guardian")
    guardian_match = False
    if ga and gb and ga.get("canon") and gb.get("canon"):
        gs = name_similarity(ga, gb)
        if gs >= 0.85:
            r.add("guardian_ge_085", w["guardian_ge_085"], ga.get("display"), gb.get("display"), note=f"similarity {gs:.2f}")
            corro.append("guardian")
            guardian_match = True
        elif gs < 0.5:
            r.add("guardian_conflict", w["guardian_conflict"], ga.get("display"), gb.get("display"), note=f"similarity {gs:.2f}")

    # gender
    gen_a, gen_b = a.get("gender"), b.get("gender")
    gender_conflict = False
    if gen_a and gen_b:
        if gen_a == gen_b:
            r.add("gender_equal", w["gender_equal"], gen_a, gen_b)
        else:
            r.add("gender_conflict", w["gender_conflict"], gen_a, gen_b)
            gender_conflict = True
    if gender_conflict and dob_conflict:
        r.hard_conflict = True

    # place
    vmatch = same_village(a.get("village"), b.get("village"))
    if vmatch == "equal":
        r.add("village_equal", w["village_equal"], a["village"]["display"], b["village"]["display"])
    elif vmatch == "fuzzy":
        r.add("village_fuzzy", w["village_fuzzy"], a["village"]["display"], b["village"]["display"])
    da_, db_ = a.get("district"), b.get("district")
    if da_ and db_:
        weak = a.get("program") == "IH" or b.get("program") == "IH"  # hiring City = work location
        if da_ == db_:
            r.add("district_equal", w["district_equal"], da_, db_)
        elif not weak:
            r.add("district_conflict", w["district_conflict"], da_, db_)
    sa_, sb_ = a.get("state"), b.get("state")
    if sa_ and sb_:
        weak = a.get("program") == "IH" or b.get("program") == "IH"
        if sa_ == sb_:
            r.add("state_equal", w.get("state_equal", 0.5), sa_, sb_)
        elif not weak:
            r.add("state_conflict", w.get("state_conflict", -0.5), sa_, sb_)

    # plausibility
    why = _implausible(a, b, cfg.get("min_age", {}))
    if why:
        r.add("implausible_timeline", w["implausible_timeline"], note=why)

    # household guard (siblings / twins): two of {guardian, phone, village} agree, distinguishing names differ
    household = sum([guardian_match, bool(shared_phone), vmatch is not None])
    if household >= g["household_signals"]:
        fs = first_name_similarity(na, nb)
        dob_strong = bool(dob_sig and dob_sig[0] in ("dob_exact", "dob_day_month_swapped", "dob_year_typo"))
        if dob_sig and dob_sig[0] == "dob_exact" and fs < g["first_name_max"]:
            r.household_guard = True
            r.add("twin_guard", w["twin_guard"], note=f"same household and DOB, first-name similarity {fs:.2f}")
        elif not dob_strong and fs < g["sibling_first_name_max"]:
            r.household_guard = True
            r.add("sibling_guard", w["sibling_guard"], note=f"same household, DOB differs, first-name similarity {fs:.2f}")

    # corroboration requires a signal independent of the name; shared household contacts don't count
    if r.household_guard:
        corro = [c for c in corro if c not in ("phone", "guardian")]
    r.corroborated = bool(corro)
    r.score = round(r.score, 2)
    return r


def decide(ps: PairScore, cfg: dict) -> str:
    """auto | review | new"""
    t = cfg["thresholds"]
    if ps.household_guard:
        return "new" if ps.score < t["review"] else "review"
    if ps.score >= t["auto"] and ps.corroborated and not ps.hard_conflict:
        return "auto"
    if ps.score >= t["review"] or (ps.hard_conflict and ps.score >= t["auto"]):
        return "review"
    return "new"
