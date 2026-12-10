"""Field extraction from OCR words: single-person forms (label -> value) and register tables."""
from __future__ import annotations

import re
import statistics

from rapidfuzz import fuzz

from ..normalize.contact import normalize_phone
from ..normalize.dates import parse_dob
from ..normalize.misc import normalize_gender
from ..normalize.places import normalize_district, normalize_state

FORM_LABELS: dict[str, list[str]] = {
    "full_name": ["full name", "name of beneficiary", "name of applicant", "name"],
    "dob": ["date of birth", "dob", "birth date"],
    "age": ["age"],
    "gender": ["gender", "sex"],
    "guardian_name": ["father guardian name", "father/guardian name", "guardian name", "father name", "fathers name", "guardian"],
    "village": ["village", "village town", "town"],
    "district": ["district"],
    "state": ["state"],
    "phone": ["mobile", "mobile no", "phone", "phone no", "contact no"],
    "education": ["education", "qualification", "class"],
    "program": ["program", "programme"],
}
REGISTER_HEADERS: dict[str, list[str]] = {
    "sl": ["sl", "sl no", "s no", "no"],
    "full_name": ["name"],
    "dob": ["age/dob", "age dob", "dob", "age"],
    "guardian_name": ["guardian", "father", "father name"],
    "village": ["village"],
    "phone": ["phone", "mobile"],
}
PROGRAMS = {"SA": "school adoption", "SD": "skill development", "IH": "impact hiring"}
OUTPUT_FIELDS = ["full_name", "dob", "gender", "guardian_name", "village", "district", "state", "phone", "education"]
_JUNK = re.compile(r"^[\W_]+$")


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z/]+", " ", s.lower()).replace("/", " ").split())


def group_lines(words: list[dict]) -> list[list[dict]]:
    """Group words into text lines by vertical overlap, each sorted left to right."""
    ws = [w for w in words if w["text"].strip() and not _JUNK.match(w["text"])]
    if not ws:
        return []
    med_h = statistics.median(w["height"] for w in ws) or 20
    lines: list[dict] = []
    for w in sorted(ws, key=lambda w: w["top"] + w["height"] / 2):
        cy = w["top"] + w["height"] / 2
        for ln in lines:
            if abs(ln["cy"] - cy) <= 0.6 * med_h:
                ln["words"].append(w)
                ln["cy"] = statistics.mean(x["top"] + x["height"] / 2 for x in ln["words"])
                break
        else:
            lines.append({"cy": cy, "words": [w]})
    return [sorted(ln["words"], key=lambda w: w["left"]) for ln in sorted(lines, key=lambda ln: ln["cy"])]


def _clean_value(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip(" :;.,_-|=~\"'`“”‘’")).strip()


def _value_words(ws: list[dict]) -> list[dict]:
    """Drop speckle read as text: short, low-confidence tokens next to real words."""
    keep = [w for w in ws if not (len(w["text"].strip("“”‘’\"'")) <= 2 and w["conf"] < 50)]
    return keep or ws


def _fix_digits(s: str) -> str:
    return s.translate(str.maketrans({"O": "0", "o": "0", "D": "0", "l": "1", "I": "1", "i": "1", "|": "1", "!": "1",
                                      "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2", "g": "9", "q": "9", "?": "7"}))


def _validate(field: str, value: str) -> tuple[str, float]:
    """Return (cleaned value, confidence multiplier)."""
    if not value:
        return value, 0.0
    if field == "phone":
        digits = re.sub(r"\D", "", _fix_digits(value))
        p, _ = normalize_phone(digits)
        return (p or digits), (1.0 if p else 0.5)
    if field == "dob":
        v = _fix_digits(value).replace(" ", "")
        v = re.sub(r"[^0-9/.\-]", "", v).replace(".", "/").replace("-", "/")
        if re.fullmatch(r"\d{1,2}", v):
            return v, 1.0  # an age
        if re.fullmatch(r"\d{2}[/17]\d{2}[/17]\d{4}", v):  # '/' read as 1 or 7
            v = f"{v[:2]}/{v[3:5]}/{v[6:]}"
        elif re.fullmatch(r"\d{8}", v):
            v = f"{v[:2]}/{v[2:4]}/{v[4:]}"
        d = parse_dob(v, None)
        return v, (1.0 if d.get("dob") else 0.5)
    if field == "gender":
        g = normalize_gender(value)
        return ({"F": "Female", "M": "Male"}.get(g, value) if g else value), (1.0 if g else 0.6)
    if field == "district":
        d = normalize_district(value)
        return (d or value), (1.0 if d else 0.8)
    if field == "state":
        st = normalize_state(value)
        return (st or value), (1.0 if st else 0.8)
    if field == "program":
        best = max(PROGRAMS.items(), key=lambda kv: fuzz.ratio(kv[1], value.lower()))
        return (best[0] if fuzz.ratio(best[1], value.lower()) >= 70 else ""), (1.0 if fuzz.ratio(best[1], value.lower()) >= 70 else 0.0)
    return value, 1.0


def _mean_conf(ws: list[dict]) -> float:
    return round(statistics.mean(w["conf"] for w in ws), 1) if ws else 0.0


def _match_label(tokens: list[str], labels: dict[str, list[str]], min_score: int = 82) -> tuple[str | None, int]:
    """Best label at the start of a line; returns (field, number of tokens consumed)."""
    best: tuple[str | None, int, float] = (None, 0, 0.0)
    for n in range(min(5, len(tokens)), 0, -1):
        head = _norm(" ".join(tokens[:n]))
        if not head:
            continue
        for field, labs in labels.items():
            for lab in labs:
                s = fuzz.ratio(head, lab)
                if s >= min_score and (s > best[2] or (s == best[2] and n > best[1])):
                    best = (field, n, s)
    return best[0], best[1]


# ------------------------------------------------------------------ forms


def extract_form(words: list[dict]) -> tuple[dict, dict]:
    lines = group_lines(words)
    fields: dict[str, str] = {}
    confs: dict[str, float] = {}
    pending: str | None = None
    pending_y = 0.0
    med_h = statistics.median([w["height"] for ln in lines for w in ln]) if lines else 20
    for line in lines:
        cy = statistics.mean(w["top"] + w["height"] / 2 for w in line)
        if pending and cy - pending_y > 2.2 * med_h:
            pending = None
        tokens = [w["text"] for w in line]
        # a label ends at the first token carrying ':' when present
        colon = next((i for i, t in enumerate(tokens) if t.endswith(":") or t == ":"), None)
        field, used = (None, 0)
        if colon is not None and colon < 5:
            field, used = _match_label(tokens[: colon + 1], FORM_LABELS, 78)
            if field:
                used = colon + 1
        if not field:
            field, used = _match_label(tokens, FORM_LABELS)
        if field and field not in fields:
            value_words = _value_words([w for w in line[used:] if not _JUNK.match(w["text"])])
            if not value_words:
                pending, pending_y = field, cy
                continue
            raw = _clean_value(" ".join(w["text"] for w in value_words))
            val, mult = _validate(field, raw)
            fields[field], confs[field] = val, round(_mean_conf(value_words) * mult, 1)
            pending = None
        elif pending and not field:
            line = _value_words(line)
            raw = _clean_value(" ".join(w["text"] for w in line))
            val, mult = _validate(pending, raw)
            fields[pending], confs[pending] = val, round(_mean_conf(line) * mult, 1)
            pending = None
    if "age" in fields and "dob" not in fields:
        fields["dob"], confs["dob"] = fields.pop("age"), confs.pop("age")
    out = {f: fields.get(f, "") for f in OUTPUT_FIELDS + ["program"]}
    return out, {f: confs.get(f, 0.0) for f in out}


# ------------------------------------------------------------------ registers


def _header_line(lines: list[list[dict]]) -> tuple[int, dict[str, int]] | None:
    for i, line in enumerate(lines):
        cols: dict[str, int] = {}
        j = 0
        while j < len(line):
            # try two-word headers first ("Sl No", "Age / DOB")
            for n in (1, 2):
                chunk = line[j:j + n]
                if len(chunk) < n:
                    continue
                f, _ = _match_label([" ".join(w["text"] for w in chunk)], REGISTER_HEADERS, 80 if n == 1 else 90)
                if f and f not in cols:
                    cols[f] = chunk[0]["left"]
                    j += n
                    break
            else:
                j += 1
        if len([c for c in cols if c != "sl"]) >= 3:
            return i, cols
    return None


REGISTER_ORDER = ["sl", "full_name", "dob", "guardian_name", "village", "phone"]


def _rows(lines: list[list[dict]], hi: int, h_lines: list[int] | None) -> list[list[dict]]:
    """Table rows below the header: bands between ruling lines when known, else text lines."""
    body = [w for ln in lines[hi + 1:] for w in ln]
    hdr_y = statistics.mean(w["top"] + w["height"] / 2 for w in lines[hi])
    ys = sorted(y for y in (h_lines or []) if y > hdr_y)
    if len(ys) >= 3:
        rows = []
        for a, b in zip(ys, ys[1:]):
            band = [w for w in body if a <= w["top"] + w["height"] / 2 < b]
            if band:
                rows.append(sorted(band, key=lambda w: w["left"]))
        return rows
    return lines[hi + 1:]


def _columns(rows: list[list[dict]], header: dict[str, int]) -> list[tuple[str, int]]:
    """Column start x positions: cluster cell starts across rows, then name clusters from the header."""
    starts = []
    for row in rows:
        prev_right = None
        for w in row:
            if prev_right is None or w["left"] - prev_right > 18:
                starts.append(w["left"])
            prev_right = w["left"] + w["width"]
    starts.sort()
    clusters: list[list[int]] = []
    for x in starts:
        if clusters and x - clusters[-1][-1] <= 45:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    min_n = max(2, int(0.35 * len(rows)))
    xs = [int(statistics.median(c)) for c in clusters if len(c) >= min_n]
    if not xs:
        return sorted(header.items(), key=lambda kv: kv[1])
    # name clusters: header anchors claim the nearest cluster; the rest follow the standard order
    names: dict[int, str] = {}
    for name, hx in header.items():
        best = min(range(len(xs)), key=lambda i: abs(xs[i] - hx))
        if abs(xs[best] - hx) <= 80 and best not in names:
            names[best] = name
    for i in range(len(xs)):
        if i in names:
            continue
        prev = max((REGISTER_ORDER.index(names[j]) for j in names if j < i), default=-1)
        nxt = min((REGISTER_ORDER.index(names[j]) for j in names if j > i), default=len(REGISTER_ORDER))
        free = [n for n in REGISTER_ORDER[prev + 1:nxt] if n not in names.values()]
        if free:
            names[i] = free[0]
    return sorted(((names[i], xs[i]) for i in names), key=lambda kv: kv[1])


def extract_register(words: list[dict], h_lines: list[int] | None = None) -> tuple[list[dict], list[dict], dict]:
    lines = group_lines(words)
    hdr = _header_line(lines)
    meta: dict = {"program": "", "district": ""}
    if hdr is None:
        return [], [], {**meta, "error": "table header not found"}
    hi, cols = hdr
    for line in lines[:hi]:
        text = " ".join(w["text"] for w in line)
        m = re.search(r"program+e?\W*(.+?)(?=district|$)", text, re.I)
        if m:
            meta["program"], _ = _validate("program", _clean_value(m.group(1)))
        m = re.search(r"district\W*(.+)$", text, re.I)
        if m:
            meta["district"], _ = _validate("district", _clean_value(re.sub(r"page\s*\d+", "", m.group(1), flags=re.I)))
    rows = _rows(lines, hi, h_lines)
    order = _columns(rows, cols)
    records, confs = [], []
    for line in rows:
        cells: dict[str, list[dict]] = {}
        for w in line:
            col = order[0][0]
            for name, x in order:
                if w["left"] >= x - 25:
                    col = name
            cells.setdefault(col, []).append(w)
        if "full_name" in cells and "sl" not in dict(order):  # serial number glued to the name
            ws = cells["full_name"]
            if len(ws) > 1 and re.fullmatch(r"\W*\d{1,2}\W*", ws[0]["text"]):
                cells["full_name"] = ws[1:]
        if len([c for c in cells if c != "sl"]) < 2 or "full_name" not in cells:
            continue
        rec, conf = {}, {}
        for f in ["full_name", "dob", "guardian_name", "village", "phone"]:
            ws = _value_words(cells.get(f, []))
            raw = _clean_value(" ".join(w["text"] for w in ws))
            val, mult = _validate(f, raw)
            rec[f], conf[f] = val, round(_mean_conf(ws) * mult, 1)
        rec["district"], conf["district"] = meta["district"], (90.0 if meta["district"] else 0.0)
        rec["gender"], conf["gender"] = "", 0.0
        rec["education"], conf["education"] = "", 0.0
        rec["program"], conf["program"] = meta["program"], (90.0 if meta["program"] else 0.0)
        records.append({f: rec.get(f, "") for f in OUTPUT_FIELDS + ["program"]})
        confs.append({f: conf.get(f, 0.0) for f in OUTPUT_FIELDS + ["program"]})
    return records, confs, meta


def detect_layout(words: list[dict]) -> str:
    lines = group_lines(words)
    if _header_line(lines) is not None:
        return "register"
    text = " ".join(w["text"] for w in words).lower()
    return "register" if "register" in text and "registration" not in text else "form"


def extract(words: list[dict], layout: str = "auto", h_lines: list[int] | None = None) -> dict:
    if layout == "auto":
        layout = detect_layout(words)
    if layout == "register":
        records, confs, meta = extract_register(words, h_lines)
        return {"layout": "register", "records": records, "confidences": confs, "meta": meta}
    rec, conf = extract_form(words)
    return {"layout": "form", "records": [rec], "confidences": [conf], "meta": {}}


def to_canonical(rec: dict) -> dict:
    """Verified OCR fields -> canonical pipeline fields (an Age/DOB cell holding a number is an age)."""
    out = {k: v for k, v in rec.items() if k in OUTPUT_FIELDS and v not in (None, "")}
    dob = str(out.get("dob", ""))
    if re.fullmatch(r"\d{1,2}", dob):
        out["age"] = out.pop("dob")
    return out
