"""Place normalization: districts against a gazetteer, villages by cleaning + phonetic canonical form."""
from __future__ import annotations

import re
from functools import lru_cache

from rapidfuzz import fuzz, process

from .names import canon_token

# Karnataka districts (canonical) with common spellings, old names and HQ city names.
DISTRICTS: dict[str, list[str]] = {
    "Bagalkote": ["bagalkot", "bagalkote"],
    "Ballari": ["bellary", "ballari"],
    "Belagavi": ["belgaum", "belagavi", "belgavi", "belgam"],
    "Bengaluru Rural": ["bangalore rural", "bengaluru rural", "doddaballapur", "devanahalli"],
    "Bengaluru Urban": ["bangalore", "bengaluru", "bangalore urban", "bengaluru urban", "blore", "bangaluru", "banglore"],
    "Bidar": ["bidar"],
    "Chamarajanagar": ["chamarajanagar", "chamrajnagar", "chamarajanagara"],
    "Chikkaballapura": ["chikballapur", "chikkaballapur", "chikkaballapura", "chickballapur"],
    "Chikkamagaluru": ["chikmagalur", "chikkamagaluru", "chikmagaluru"],
    "Chitradurga": ["chitradurga", "chitrdurga"],
    "Dakshina Kannada": ["dakshina kannada", "mangalore", "mangaluru", "south canara", "dk"],
    "Davanagere": ["davangere", "davanagere"],
    "Dharwad": ["dharwad", "hubli", "hubballi", "dharwar"],
    "Gadag": ["gadag"],
    "Hassan": ["hassan", "hasan"],
    "Haveri": ["haveri"],
    "Kalaburagi": ["gulbarga", "kalaburagi", "kalburgi"],
    "Kodagu": ["kodagu", "coorg", "madikeri"],
    "Kolar": ["kolar", "kolara"],
    "Koppal": ["koppal"],
    "Mandya": ["mandya"],
    "Mysuru": ["mysore", "mysuru", "mysuru city", "maisuru"],
    "Raichur": ["raichur"],
    "Ramanagara": ["ramanagara", "ramanagaram", "ramnagar"],
    "Shivamogga": ["shimoga", "shivamogga", "shimogga"],
    "Tumakuru": ["tumkur", "tumakuru", "tumkuru"],
    "Udupi": ["udupi", "udipi"],
    "Uttara Kannada": ["uttara kannada", "karwar", "north canara"],
    "Vijayapura": ["bijapur", "vijayapura"],
    "Vijayanagara": ["hospet", "hosapete", "vijayanagara"],
    "Yadgir": ["yadgir", "yadagiri"],
}
_ALIASES = {alias: canon for canon, aliases in DISTRICTS.items() for alias in aliases + [canon.lower()]}

# Major districts in other states for district-to-state inference and canonicalization.
STATE_DISTRICTS: dict[str, dict[str, list[str]]] = {
    "Telangana": {
        "Hyderabad": ["hyderabad", "hyd", "secunderabad"],
        "Warangal": ["warangal", "hanamkonda", "hanumakonda"],
        "Nizamabad": ["nizamabad"],
        "Karimnagar": ["karimnagar"],
        "Khammam": ["khammam"],
        "Rangareddy": ["rangareddy", "ranga reddy", "shamshabad"],
        "Medchal-Malkajgiri": ["medchal", "malkajgiri", "medchal malkajgiri"],
        "Nalgonda": ["nalgonda"],
        "Mahabubnagar": ["mahabubnagar", "mahbubnagar"],
    },
    "Andhra Pradesh": {
        "Visakhapatnam": ["visakhapatnam", "vizag", "vishakhapatnam"],
        "Vijayawada": ["vijayawada", "ntr", "krishna"],
        "Guntur": ["guntur"],
        "Tirupati": ["tirupati", "chittoor"],
        "Kurnool": ["kurnool"],
        "Kakinada": ["kakinada", "east godavari"],
        "Nellore": ["nellore", "spsr nellore"],
        "Anantapur": ["anantapur", "anantapuramu"],
    },
    "Tamil Nadu": {
        "Chennai": ["chennai", "madras"],
        "Coimbatore": ["coimbatore", "kovai"],
        "Madurai": ["madurai"],
        "Tiruchirappalli": ["tiruchirappalli", "trichy", "tiruchy"],
        "Salem": ["salem"],
        "Tirunelveli": ["tirunelveli", "nellai"],
        "Erode": ["erode"],
        "Vellore": ["vellore"],
    },
    "Maharashtra": {
        "Mumbai": ["mumbai", "bombay", "mumbai suburban"],
        "Pune": ["pune", "poona"],
        "Nagpur": ["nagpur"],
        "Nashik": ["nashik", "nasik"],
        "Thane": ["thane"],
        "Aurangabad": ["aurangabad", "chhatrapati sambhajinagar"],
    },
    "Kerala": {
        "Ernakulam": ["ernakulam", "kochi", "cochin"],
        "Thiruvananthapuram": ["thiruvananthapuram", "trivandrum"],
        "Kozhikode": ["kozhikode", "calicut"],
        "Thrissur": ["thrissur", "trichur"],
    },
}
_OTHER_DISTRICT_ALIASES: dict[str, tuple[str, str]] = {
    alias: (canon, state_name)
    for state_name, dist_map in STATE_DISTRICTS.items()
    for canon, aliases in dist_map.items()
    for alias in aliases + [canon.lower()]
}
_KARNATAKA_DISTRICT_ALIASES = set(_ALIASES) | {
    "bengaluru",
    "bengaluru north",
    "bengaluru south",
    "bengaluru east",
    "bengaluru west",
    "bangalore north",
    "bangalore south",
}

# Indian states and union territories (canonical) with common abbreviations and legacy spellings.
STATES: dict[str, list[str]] = {
    "Andhra Pradesh": ["ap", "andhra"],
    "Arunachal Pradesh": ["ar"],
    "Assam": ["as"],
    "Bihar": ["br"],
    "Chhattisgarh": ["cg", "ct", "chattisgarh"],
    "Goa": ["ga"],
    "Gujarat": ["gj"],
    "Haryana": ["hr"],
    "Himachal Pradesh": ["hp"],
    "Jharkhand": ["jh"],
    "Karnataka": ["ka", "kar", "karnatak"],
    "Kerala": ["kl"],
    "Madhya Pradesh": ["mp"],
    "Maharashtra": ["mh"],
    "Manipur": ["mn"],
    "Meghalaya": ["ml"],
    "Mizoram": ["mz"],
    "Nagaland": ["nl"],
    "Odisha": ["od", "or", "orissa"],
    "Punjab": ["pb"],
    "Rajasthan": ["rj"],
    "Sikkim": ["sk"],
    "Tamil Nadu": ["tn", "tamilnadu"],
    "Telangana": ["tg", "ts"],
    "Tripura": ["tr"],
    "Uttar Pradesh": ["up"],
    "Uttarakhand": ["uk", "ua", "uttaranchal"],
    "West Bengal": ["wb"],
    "Andaman and Nicobar Islands": ["an", "andaman and nicobar", "andaman & nicobar", "andaman & nicobar islands"],
    "Chandigarh": ["ch"],
    "Dadra and Nagar Haveli and Daman and Diu": [
        "dn", "dd", "dnhdd", "dadra and nagar haveli", "daman and diu", "dadra & nagar haveli", "daman & diu",
    ],
    "Delhi": ["dl", "new delhi", "nct of delhi"],
    "Jammu and Kashmir": ["jk", "j&k", "jammu & kashmir"],
    "Ladakh": ["la"],
    "Lakshadweep": ["ld"],
    "Puducherry": ["py", "pondicherry"],
}
_STATE_ALIASES = {alias: canon for canon, aliases in STATES.items() for alias in aliases + [canon.lower()]}
_STATE_SUFFIX_RE = re.compile(r"\b(state|india)\b\.?", re.I)
_SUFFIX_RE = re.compile(
    r"\b(dist|district|dt|tq|taluk|taluka|tehsil|village|vill|vlg|post|po|hobli|city|town|rural urban|karnataka|ka|india)\b\.?",
    re.I,
)
_STREET_RE = re.compile(
    r"\b(road|rd|cross|main|street|st|near|opp|ward|layout|lane|house|no|flat|block|stage|phase|behind|bus|stand|temple)\b",
    re.I,
)


def _clean(s) -> str:
    if s is None:
        return ""
    s = str(s).lower()
    s = _SUFFIX_RE.sub(" ", s)
    s = re.sub(r"[^a-z\s]", " ", s)
    return " ".join(s.split())


@lru_cache(maxsize=20_000)
def normalize_state(raw) -> str | None:
    if raw is None:
        return None
    s = str(raw).lower()
    s = _STATE_SUFFIX_RE.sub(" ", s)
    s = re.sub(r"[^a-z\s]", " ", s)
    s = " ".join(s.split())
    if not s:
        return None
    if s in _STATE_ALIASES:
        return _STATE_ALIASES[s]
    if len(s) >= 4:
        hit = process.extractOne(s, [k for k in _STATE_ALIASES if len(k) >= 4], scorer=fuzz.WRatio, score_cutoff=88)
        if hit:
            return _STATE_ALIASES[hit[0]]
    return s.title()


def extract_state_from_address(raw) -> str | None:
    """Extract a recognized Indian state/UT name from a free-text address if present."""
    if not raw:
        return None
    parts = [p.strip() for p in re.split(r"[,;\n]", str(raw)) if p.strip()]
    for p in reversed(parts):
        s = re.sub(r"[^a-z\s]", " ", _STATE_SUFFIX_RE.sub(" ", str(p).lower()))
        s = " ".join(s.split())
        if not s:
            continue
        if s in _STATE_ALIASES:
            return _STATE_ALIASES[s]
        if len(s) >= 4:
            hit = process.extractOne(s, [k for k in _STATE_ALIASES if len(k) >= 4], scorer=fuzz.ratio, score_cutoff=88)
            if hit:
                return _STATE_ALIASES[hit[0]]
    return None


def infer_state_for_district(district: str | None) -> str | None:
    """Infer state from a canonical or aliased district name when known."""
    if not district:
        return None
    cleaned = _clean(district)
    if not cleaned:
        return None
    if cleaned in _KARNATAKA_DISTRICT_ALIASES:
        return "Karnataka"
    if cleaned in _OTHER_DISTRICT_ALIASES:
        return _OTHER_DISTRICT_ALIASES[cleaned][1]
    norm = normalize_district(district)
    if norm:
        nl = norm.lower()
        if nl in _KARNATAKA_DISTRICT_ALIASES:
            return "Karnataka"
        if nl in _OTHER_DISTRICT_ALIASES:
            return _OTHER_DISTRICT_ALIASES[nl][1]
    return None


@lru_cache(maxsize=20_000)
def normalize_district(raw) -> str | None:
    s = _clean(raw)
    if not s:
        return None
    if s in _ALIASES:
        return _ALIASES[s]
    if s in _OTHER_DISTRICT_ALIASES:
        return _OTHER_DISTRICT_ALIASES[s][0]
    hit = process.extractOne(s, list(_ALIASES), scorer=fuzz.WRatio, score_cutoff=86)
    if hit:
        return _ALIASES[hit[0]]
    return s.title()


def normalize_village(raw) -> dict | None:
    s = _clean(raw)
    if not s:
        return None
    return {"clean": s, "canon": " ".join(canon_token(t) for t in s.split()), "display": s.title()}


def parse_address(raw) -> tuple[dict | None, str | None]:
    """Extract (village, district) from a free-text address like '#12, 2nd Cross, Hosahalli, Mandya Dist'."""
    if not raw:
        return None, None
    parts = [p.strip() for p in re.split(r"[,;\n]", str(raw)) if p.strip()]
    district = None
    rest = []
    for p in parts:
        c = _clean(p)
        if not c:
            continue
        if district is None and (c in _ALIASES or process.extractOne(c, list(_ALIASES), scorer=fuzz.ratio, score_cutoff=88)):
            district = normalize_district(c)
            continue
        if _STREET_RE.search(p) or re.search(r"\d", p):
            continue
        rest.append(p)
    village = normalize_village(rest[-1]) if rest else None
    return village, district


def same_village(a: dict | None, b: dict | None) -> str | None:
    """Return 'equal', 'fuzzy' or None."""
    if not a or not b:
        return None
    if a["clean"] == b["clean"] or a["canon"] == b["canon"]:
        return "equal"
    if fuzz.ratio(a["canon"], b["canon"]) >= 80:
        return "fuzzy"
    return None
