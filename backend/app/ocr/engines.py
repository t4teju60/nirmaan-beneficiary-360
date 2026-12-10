"""OCR engines behind one interface: `extract(image) -> {text, words[], confidences}`.

A word is {text, conf (0-100), left, top, width, height}. Another engine (e.g. a vision LLM) only has to
return the same shape.
"""
from __future__ import annotations

import json
import logging
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from PIL import Image

from ..config import get_settings

log = logging.getLogger("ocr")


class OcrEngine(Protocol):
    name: str

    def extract(self, image: Image.Image, *, source_sha256: str | None = None) -> dict: ...


def _result(words: list[dict]) -> dict:
    from .extract import group_lines

    text = "\n".join(" ".join(w["text"] for w in line) for line in group_lines(words))
    return {"text": text, "words": words, "confidences": [w["conf"] for w in words]}


class TesseractEngine:
    name = "tesseract"

    def extract(self, image: Image.Image, *, source_sha256: str | None = None) -> dict:
        import pytesseract

        data = pytesseract.image_to_data(image, config="--oem 1 --psm 11", output_type=pytesseract.Output.DICT)
        words = []
        for i, t in enumerate(data["text"]):
            t = (t or "").strip()
            conf = float(data["conf"][i])
            if not t or conf < 0:
                continue
            words.append({"text": t, "conf": conf, "left": data["left"][i], "top": data["top"][i],
                          "width": data["width"][i], "height": data["height"][i]})
        return _result(words)


# Layout used by the synthetic scans (datagen/scans.py); the mock lays words out the same way so the
# real field-extraction code runs on its output.
_FORM_LABELS = [("full_name", "Full Name:"), ("dob", "Date of Birth:"), ("gender", "Gender:"),
                ("guardian_name", "Father/Guardian Name:"), ("village", "Village:"), ("district", "District:"),
                ("phone", "Mobile:"), ("education", "Education:"), ("program", "Program:")]
_REG_COLS = [("sl", "Sl No"), ("full_name", "Name"), ("dob", "Age/DOB"), ("guardian_name", "Guardian"),
             ("village", "Village"), ("phone", "Phone")]
_REG_X = [50, 135, 425, 600, 860, 1030]
_PROGRAM_NAMES = {"SA": "School Adoption", "SD": "Skill Development", "IH": "Impact Hiring"}


def _words_at(text: str, left: int, top: int, conf: float = 96.0, h: int = 30) -> list[dict]:
    out, x = [], left
    for t in text.split():
        w = max(10, 17 * len(t))
        out.append({"text": t, "conf": conf, "left": x, "top": top, "width": w, "height": h})
        x += w + 12
    return out


class MockOcrEngine:
    """Returns the known ground truth for the synthetic scans (tests and demos without Tesseract)."""

    name = "mock"

    def __init__(self, truth_path: str | None = None):
        self.truth_path = truth_path or get_settings().ocr_ground_truth_path

    def _by_sha(self) -> dict:
        p = Path(self.truth_path)
        if not p.exists():
            return {}
        images = json.loads(p.read_text()).get("images", {})
        return {v["sha256"]: v for v in images.values()}

    def extract(self, image: Image.Image, *, source_sha256: str | None = None) -> dict:
        t = self._by_sha().get(source_sha256 or "")
        if t is None:
            return {"text": "", "words": [], "confidences": []}
        words: list[dict] = []
        if t["layout"] == "form":
            words += _words_at("NIRMAAN REGISTRATION FORM", 300, 90)
            r = {**t["records"][0], "program": _PROGRAM_NAMES.get(t["records"][0]["program"], "")}
            y = 305
            for key, lab in _FORM_LABELS:
                words += _words_at(lab, 90, y)
                words += _words_at(str(r.get(key, "")), 480, y)
                y += 115
        else:
            words += _words_at("NIRMAAN BENEFICIARY REGISTER", 280, 70)
            words += _words_at(f"Program: {_PROGRAM_NAMES.get(t['program'], '')}", 70, 185)
            words += _words_at(f"District: {t['district']}", 700, 185)
            top, row_h = 315, 82
            for c, (_, lab) in enumerate(_REG_COLS):
                words += _words_at(lab, _REG_X[c] + 10, top)
            for i, r in enumerate(t["records"], start=1):
                y = top + i * row_h
                vals = [str(i)] + [str(r.get(k, "")) for k, _ in _REG_COLS[1:]]
                for c, v in enumerate(vals):
                    words += _words_at(v, _REG_X[c] + 10, y)
        return _result(words)


@lru_cache
def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def get_engine() -> OcrEngine:
    name = get_settings().ocr_engine
    if name == "mock":
        return MockOcrEngine()
    if not tesseract_available():
        log.warning("tesseract not installed; falling back to the mock OCR engine")
        return MockOcrEngine()
    return TesseractEngine()
