"""Synthetic scanned paper records (plan 12.7). ALL DATA IS SYNTHETIC.

Draws people from the generated ground-truth population (datagen/out/truth/persons.csv), so scanned
people also exist in the spreadsheets, and renders:
  scans/forms/form_0001.png ...        single-person "Nirmaan Registration Form" pages
  scans/registers/register_01.png ...  register pages (a 12-15 row table)
  scans/ocr_ground_truth.json          the exact expected fields per image (keyed by file name and sha256)

Usage: python -m datagen.scans --seed 42 --out datagen/out [--forms 40 --registers 6]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
from datetime import date
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H = 1240, 1754  # A4 at 150 dpi
PROGRAM_NAMES = {"SA": "School Adoption", "SD": "Skill Development", "IH": "Impact Hiring"}
PROGRAM_PORTAL = {"SA": "SCHOOL", "SD": "SKILLS", "IH": "HIRING"}

PRINT_FONTS = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
]
BOLD_FONTS = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
] + PRINT_FONTS
HAND_FONTS = [
    "/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf",
    "/System/Library/Fonts/Noteworthy.ttc",
    "/System/Library/Fonts/MarkerFelt.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
]
FORM_FIELDS = [
    ("full_name", "Full Name"),
    ("dob", "Date of Birth"),
    ("gender", "Gender"),
    ("guardian_name", "Father/Guardian Name"),
    ("village", "Village"),
    ("district", "District"),
    ("phone", "Mobile"),
    ("education", "Education"),
    ("program", "Program"),
]
REGISTER_COLS = [("sl", "Sl No"), ("full_name", "Name"), ("dob", "Age/DOB"), ("guardian_name", "Guardian"),
                 ("village", "Village"), ("phone", "Phone")]
REGISTER_X = [50, 135, 425, 600, 860, 1030, 1200]


def _font(cands: list[str], size: int):
    for p in cands:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _education(age: int) -> str:
    if age < 16:
        return f"Class {max(1, min(10, age - 5))}"
    return "Class 12" if age >= 18 else "Class 10"


def _person_fields(p: dict, rng: random.Random, as_of: date, allow_age: bool) -> dict:
    dob = date.fromisoformat(p["dob"])
    age = as_of.year - dob.year - ((as_of.month, as_of.day) < (dob.month, dob.day))
    phone = p["own_phone"] or p["guardian_phone"]
    return {
        "full_name": p["full_name"],
        "dob": str(age) if (allow_age and rng.random() < 0.3) else dob.strftime("%d/%m/%Y"),
        "gender": {"F": "Female", "M": "Male"}.get(p["gender"], p["gender"]),
        "guardian_name": p["guardian_name"],
        "village": p["village"],
        "district": p["district"],
        "phone": phone,
        "education": _education(age),
    }


# ------------------------------------------------------------------ noise


def degrade(img: Image.Image, rng: random.Random, heavy: bool) -> Image.Image:
    img = img.convert("L")
    # uneven contrast: a soft horizontal/vertical gradient
    grad = Image.linear_gradient("L").resize(img.size).rotate(rng.choice([0, 90, 180, 270]), expand=False)
    img = Image.blend(img, Image.eval(grad, lambda v: 255 - v // (3 if heavy else 6)), 0.25 if heavy else 0.12)
    # faint shadow edge on one side
    shadow = Image.new("L", img.size, 255)
    d = ImageDraw.Draw(shadow)
    edge, left = rng.randint(30, 90), rng.random() < 0.5
    for i in range(edge):
        v = int(150 + 105 * i / edge)
        x = i if left else img.width - 1 - i
        d.line([(x, 0), (x, img.height)], fill=v)
    img = ImageChops.multiply(img, shadow)
    # speckle
    px = img.load()
    for _ in range((9000 if heavy else 2500)):
        x, y = rng.randrange(img.width), rng.randrange(img.height)
        px[x, y] = rng.randint(0, 90)
    # rotation +/- 3 degrees, blur
    img = img.rotate(rng.uniform(-3, 3), resample=Image.BICUBIC, expand=False, fillcolor=245)
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(1.0, 1.6) if heavy else rng.uniform(0.3, 0.8)))
    if heavy:  # JPEG-like artefacts
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=25)
        img = Image.open(io.BytesIO(buf.getvalue())).convert("L")
    return img


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ------------------------------------------------------------------ rendering


def render_form(fields: dict, program: str, serial: str, rng: random.Random, hand: bool) -> Image.Image:
    img = Image.new("L", (W, H), 250)
    d = ImageDraw.Draw(img)
    title, small, label = _font(BOLD_FONTS, 44), _font(PRINT_FONTS, 22), _font(PRINT_FONTS, 32)
    value_font = _font(HAND_FONTS, 40) if hand else _font(PRINT_FONTS, 34)
    d.text((W // 2, 110), "NIRMAAN REGISTRATION FORM", font=title, fill=20, anchor="mm")
    d.text((W // 2, 160), "Beneficiary registration - SYNTHETIC DEMO DATA, not a real person", font=small, fill=80, anchor="mm")
    d.text((W - 90, 220), f"Form No. {serial}", font=small, fill=60, anchor="rm")
    d.rectangle([60, 250, W - 60, 1400], outline=90, width=2)
    values = {**fields, "program": PROGRAM_NAMES[program]}
    y = 320
    for key, lab in FORM_FIELDS:
        d.text((90, y), f"{lab}:", font=label, fill=25, anchor="lm")
        d.line([(470, y + 24), (W - 100, y + 24)], fill=185, width=1)
        d.text((480 + rng.randint(0, 15), y + rng.randint(-4, 2)), values[key], font=value_font, fill=rng.randint(10, 50), anchor="lm")
        y += 115
    d.text((90, 1480), "Signature of applicant: ____________________", font=small, fill=60)
    d.text((90, 1530), "For office use only. Synthetic record generated for testing.", font=small, fill=110)
    return img


def render_register(rows: list[dict], program: str, district: str, page: int, rng: random.Random, hand: bool) -> Image.Image:
    img = Image.new("L", (W, H), 250)
    d = ImageDraw.Draw(img)
    title, small, head = _font(BOLD_FONTS, 40), _font(PRINT_FONTS, 22), _font(BOLD_FONTS, 26)
    cands, base = (HAND_FONTS, 27) if hand else (PRINT_FONTS, 24)
    d.text((W // 2, 90), "NIRMAAN BENEFICIARY REGISTER", font=title, fill=20, anchor="mm")
    d.text((W // 2, 135), "SYNTHETIC DEMO DATA - not real people", font=small, fill=90, anchor="mm")
    d.text((70, 200), f"Program: {PROGRAM_NAMES[program]}", font=_font(PRINT_FONTS, 28), fill=30, anchor="lm")
    d.text((700, 200), f"District: {district}", font=_font(PRINT_FONTS, 28), fill=30, anchor="lm")
    d.text((W - 70, 245), f"Page {page}", font=small, fill=80, anchor="rm")
    top, row_h = 290, 82
    n = len(rows) + 1
    for i in range(n + 1):
        d.line([(REGISTER_X[0], top + i * row_h), (REGISTER_X[-1], top + i * row_h)], fill=140, width=2)
    for x in REGISTER_X:
        d.line([(x, top), (x, top + n * row_h)], fill=140, width=2)
    for c, (_, lab) in enumerate(REGISTER_COLS):
        d.text((REGISTER_X[c] + 10, top + row_h // 2), lab, font=head, fill=20, anchor="lm")
    for r, row in enumerate(rows, start=1):
        y = top + r * row_h + row_h // 2
        vals = [str(r)] + [row[k] for k, _ in REGISTER_COLS[1:]]
        for c, v in enumerate(vals):
            width = REGISTER_X[c + 1] - REGISTER_X[c] - 22
            size = base
            cell = _font(cands, size)
            while size > 14 and d.textlength(v, font=cell) > width:  # shrink to fit the cell, like a writer would
                size -= 1
                cell = _font(cands, size)
            d.text((REGISTER_X[c] + 8 + rng.randint(0, 4), y + rng.randint(-3, 3)), v, font=cell, fill=rng.randint(10, 50), anchor="lm")
    return img


# ------------------------------------------------------------------ driver


def generate_scans(out: Path, seed: int = 42, n_forms: int = 40, n_registers: int = 6) -> dict:
    truth_dir = out / "truth"
    persons = list(csv.DictReader(open(truth_dir / "persons.csv")))
    stats = json.loads((truth_dir / "stats.json").read_text())
    as_of = date.fromisoformat(stats.get("as_of", "2025-06-30"))
    records = list(csv.DictReader(open(truth_dir / "source_to_person.csv")))
    in_portals: dict[str, list[str]] = {}
    for r in records:
        in_portals.setdefault(r["person_id"], []).append(r["portal"])
    rng = random.Random(seed * 7919 + 13)
    pool = [p for p in persons if p["programs"] and p["person_id"] in in_portals and p["dob"]]
    rng.shuffle(pool)

    scans = out / "scans"
    (scans / "forms").mkdir(parents=True, exist_ok=True)
    (scans / "registers").mkdir(parents=True, exist_ok=True)
    truth: dict = {"_note": "SYNTHETIC. Expected extraction per scanned image.", "images": {}}
    used = 0
    for i in range(1, n_forms + 1):
        p = pool[used]
        used += 1
        prog = p["programs"].split(";")[0].split(":")[0]
        fields = _person_fields(p, rng, as_of, allow_age=False)
        heavy = rng.random() < 0.2
        hand = rng.random() < 0.5
        img = degrade(render_form(fields, prog, f"NRF-{seed}-{i:04d}", rng, hand), rng, heavy)
        data = _png_bytes(img)
        name = f"forms/form_{i:04d}.png"
        (scans / name).write_bytes(data)
        truth["images"][name] = {
            "sha256": hashlib.sha256(data).hexdigest(), "layout": "form", "heavy_degradation": heavy, "handwriting_font": hand,
            "program": prog, "portal": PROGRAM_PORTAL[prog],
            "records": [{**fields, "program": prog, "person_id": p["person_id"], "in_portals": sorted(set(in_portals[p["person_id"]]))}],
        }
    # registers: people from one district and program per page
    by_dp: dict[tuple, list[dict]] = {}
    for p in pool[used:]:
        prog = p["programs"].split(";")[0].split(":")[0]
        by_dp.setdefault((p["district"], prog), []).append(p)
    groups = sorted(by_dp.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    for page in range(1, n_registers + 1):
        (district, prog), people = groups[(page - 1) % len(groups)]
        k = rng.randint(12, 15)
        chosen = people[:k]
        by_dp[(district, prog)] = people[k:]
        groups[(page - 1) % len(groups)] = ((district, prog), people[k:])
        rows = [_person_fields(p, rng, as_of, allow_age=True) for p in chosen]
        hand = rng.random() < 0.5
        heavy = rng.random() < 0.2
        img = degrade(render_register(rows, prog, district, page, rng, hand), rng, heavy)
        data = _png_bytes(img)
        name = f"registers/register_{page:02d}.png"
        (scans / name).write_bytes(data)
        truth["images"][name] = {
            "sha256": hashlib.sha256(data).hexdigest(), "layout": "register", "heavy_degradation": heavy, "handwriting_font": hand,
            "program": prog, "portal": PROGRAM_PORTAL[prog], "district": district,
            "records": [{**{k: v for k, v in r.items() if k in dict(REGISTER_COLS)}, "district": district, "program": prog,
                         "person_id": p["person_id"], "in_portals": sorted(set(in_portals[p["person_id"]]))}
                        for r, p in zip(rows, chosen)],
        }
    (scans / "ocr_ground_truth.json").write_text(json.dumps(truth, indent=1))
    return {"forms": n_forms, "registers": n_registers,
            "register_rows": sum(len(v["records"]) for v in truth["images"].values() if v["layout"] == "register")}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="datagen/out")
    ap.add_argument("--forms", type=int, default=40)
    ap.add_argument("--registers", type=int, default=6)
    a = ap.parse_args()
    print(generate_scans(Path(a.out), a.seed, a.forms, a.registers))


if __name__ == "__main__":
    main()
