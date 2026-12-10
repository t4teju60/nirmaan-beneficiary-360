"""Tolerant CSV/XLSX parsing and automatic column mapping (plan 6.1)."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from rapidfuzz import fuzz

# canonical field -> header aliases seen in the wild
ALIASES: dict[str, list[str]] = {
    "portal_record_id": ["student id", "candidate id", "applicant ref", "applicant id", "beneficiary id", "id", "reg no",
                         "registration no", "enrollment no", "roll no", "ref no", "admission no"],
    "full_name": ["student name", "name of student", "name of candidate", "candidate name", "full name", "name",
                  "applicant name", "beneficiary name", "student full name"],
    "gender": ["gender", "sex", "gender m f", "m f", "boy girl"],
    "dob": ["dob", "date of birth", "birth date", "d o b", "birthdate"],
    "age": ["age", "age years", "age yrs", "age in years"],
    "guardian_name": ["father guardian name", "father s name", "fathers name", "guardian name", "parent name",
                      "father name", "guardian", "parent guardian", "mother guardian name"],
    "guardian_phone": ["guardian mobile", "parent mobile no", "parent mobile", "guardian phone", "father mobile",
                       "parent contact", "guardian contact"],
    "phone": ["mobile", "phone", "phone 1", "mobile no", "mobile number", "contact no", "contact number", "phone number",
              "primary phone"],
    "alt_phone": ["phone 2", "alternate phone", "alternate mobile", "other phone", "secondary phone"],
    "email": ["email", "email id", "e mail", "mail id", "email address"],
    "village": ["village", "village name", "habitation", "gram", "locality"],
    "district": ["district", "dist", "district name"],
    "state": ["state", "state name", "province"],
    "address": ["address", "full address", "residential address", "home address"],
    "city": ["city", "work location", "location", "town"],
    "education": ["class", "standard", "qualification", "highest education", "education", "highest qualification",
                  "grade class", "std"],
    "aadhaar": ["aadhaar", "aadhar", "aadhaar no", "aadhar number", "uid", "aadhaar number"],
    "start_date": ["admission date", "batch start", "date of joining", "start date", "enrollment date", "joining date",
                   "doj", "date of admission"],
    "exit_date": ["exit date", "batch end", "end date", "date of exit", "leaving date", "completion date"],
    "status": ["programme status", "program status", "status", "retention status", "enrollment status", "current status"],
    "project_name": ["academic year", "project", "project name", "cohort"],
    "school_name": ["school name", "school", "name of school"],
    "attendance_pct": ["attendance", "attendance pct", "attendance percent", "attendance %"],
    "annual_grade": ["annual grade", "grade", "result", "final grade"],
    "course": ["course", "course name", "trade", "sector"],
    "batch": ["batch", "batch code", "batch id", "batch no"],
    "certified": ["certified", "certified y n", "certification", "certificate"],
    "score": ["score", "marks", "assessment score", "final score"],
    "employer": ["employer", "company", "employer name", "organisation", "organization"],
    "designation": ["designation", "role", "job role", "position", "job title"],
    "salary_band": ["salary band", "salary", "ctc", "salary range", "monthly salary"],
    "preferred_language": ["preferred language", "language"],
}
TOTAL_RE = re.compile(r"^\s*(grand\s+)?total", re.I)


def _norm_header(h) -> str:
    s = str(h or "").lower().replace("%", " pct ").replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def header_score(h) -> tuple[str | None, float]:
    nh = _norm_header(h)
    if not nh:
        return None, 0.0
    best, best_s = None, 0.0
    for field, aliases in ALIASES.items():
        for a in aliases:
            na = _norm_header(a)
            s = 100.0 if nh == na else fuzz.token_sort_ratio(nh, na) * 0.97
            if s > best_s:
                best, best_s = field, s
    return best, best_s


def suggest_mapping(headers: list[str], extra_aliases: dict[str, list[str]] | None = None) -> dict[str, str | None]:
    """header -> canonical field (or None). Greedy by best score; each field used once; threshold 75."""
    scored = []
    for h in headers:
        nh = _norm_header(h)
        if not nh:
            continue
        for field, aliases in ALIASES.items():
            al = aliases + (extra_aliases or {}).get(field, [])
            s = max((100.0 if nh == _norm_header(a) else fuzz.token_sort_ratio(nh, _norm_header(a)) * 0.97) for a in al)
            scored.append((s, h, field))
    scored.sort(key=lambda x: (-x[0], headers.index(x[1])))
    out: dict[str, str | None] = {h: None for h in headers if _norm_header(h)}
    used: set[str] = set()
    for s, h, field in scored:
        if s < 75 or out.get(h) or field in used:
            continue
        out[h] = field
        used.add(field)
    return out


def _fill_merged(ws) -> None:
    for rng in list(ws.merged_cells.ranges):
        val = ws.cell(rng.min_row, rng.min_col).value
        ws.unmerge_cells(str(rng))
        for row in ws.iter_rows(min_row=rng.min_row, max_row=rng.max_row, min_col=rng.min_col, max_col=rng.max_col):
            for c in row:
                c.value = val


def read_grid(data: bytes, filename: str) -> list[list]:
    ext = Path(filename).suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), data_only=True)
        ws = wb.worksheets[0]
        _fill_merged(ws)
        return [list(r) for r in ws.iter_rows(values_only=True)]
    if ext in (".csv", ".txt"):
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        dialect = csv.excel
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        except csv.Error:
            pass
        return [list(r) for r in csv.reader(io.StringIO(text), dialect)]
    raise ValueError(f"unsupported file type: {ext}")


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def detect_header(grid: list[list], scan: int = 15) -> int:
    best_i, best = 0, -1.0
    for i, row in enumerate(grid[:scan]):
        cells = [c for c in row if not _blank(c)]
        if len(cells) < 2:
            continue
        hits = sum(1 for c in cells if isinstance(c, str) and header_score(c)[1] >= 80)
        strings = sum(1 for c in cells if isinstance(c, str))
        score = hits * 10 + strings + len(cells) * 0.1
        if score > best:
            best_i, best = i, score
    return best_i


def parse_table(data: bytes, filename: str) -> dict:
    """Returns {headers, rows (list of dict header->value with _row), header_row, skipped}."""
    grid = read_grid(data, filename)
    if not grid:
        return {"headers": [], "rows": [], "header_row": 0, "skipped": []}
    hi = detect_header(grid)
    raw_headers = grid[hi]
    headers, seen = [], {}
    for j, h in enumerate(raw_headers):
        name = " ".join(str(h).split()) if not _blank(h) else f"Column {j + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        headers.append(name)
    rows, skipped = [], []
    for i, r in enumerate(grid[hi + 1:], start=hi + 2):  # 1-based spreadsheet row numbers
        vals = list(r) + [None] * (len(headers) - len(r))
        if all(_blank(v) for v in vals):
            continue
        first = next((v for v in vals if not _blank(v)), None)
        nonblank = sum(1 for v in vals if not _blank(v))
        if isinstance(first, str) and TOTAL_RE.match(first) and nonblank <= 3:
            skipped.append({"row": i, "reason": "totals_row"})
            continue
        if nonblank == 1 and len(headers) > 3:
            skipped.append({"row": i, "reason": "single_cell_row"})
            continue
        row = {h: (vals[j] if j < len(vals) else None) for j, h in enumerate(headers)}
        row["_row"] = i
        rows.append(row)
    # drop placeholder columns that are entirely empty
    headers = [h for h in headers if not (h.startswith("Column ") and all(_blank(r.get(h)) for r in rows))]
    return {"headers": headers, "rows": rows, "header_row": hi + 1, "skipped": skipped}


def apply_mapping(row: dict, mapping: dict[str, str | None]) -> dict:
    out: dict = {}
    for header, field in mapping.items():
        if field and header in row:
            v = row[header]
            if field in out and out[field] not in (None, ""):
                continue
            out[field] = v
    return out
