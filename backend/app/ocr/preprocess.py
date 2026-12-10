"""Image preprocessing for OCR: grayscale, deskew, denoise, adaptive threshold, ruling-line removal.

Returns the cleaned image plus `info` with the skew angle and the y positions of horizontal ruling lines
(used to segment register rows).
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image


def _skew_angle(gray: np.ndarray) -> float:
    """Projection-profile deskew: the angle whose row sums are most 'peaky' (text lines align with rows)."""
    h, w = gray.shape
    scale = 800 / max(w, 1)
    small = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    binary = cv2.adaptiveThreshold(small, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 15)
    center = (binary.shape[1] / 2, binary.shape[0] / 2)
    best, best_score = 0.0, -1.0
    for angle in np.arange(-4.0, 4.01, 0.25):
        m = cv2.getRotationMatrix2D(center, angle, 1.0)
        rot = cv2.warpAffine(binary, m, (binary.shape[1], binary.shape[0]), flags=cv2.INTER_NEAREST)
        score = float(np.var(rot.sum(axis=1)))
        if score > best_score:
            best, best_score = float(angle), score
    return best


def _line_positions(mask: np.ndarray, axis: int, min_frac: float) -> list[int]:
    prof = (mask > 0).sum(axis=axis)
    length = mask.shape[axis]
    idx = np.where(prof > min_frac * length)[0]
    out: list[int] = []
    for i in idx:
        if out and i - out[-1][-1] <= 6:
            out[-1].append(int(i))
        else:
            out.append([int(i)])
    return [int(np.mean(g)) for g in out]


def preprocess(img: Image.Image, binarize: bool = False) -> tuple[Image.Image, dict]:
    gray = np.array(img.convert("L"))
    angle = _skew_angle(gray)
    if abs(angle) >= 0.25:
        h, w = gray.shape
        m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        gray = cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=245)
    den = cv2.medianBlur(gray, 3)
    binary = cv2.adaptiveThreshold(den, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 35, 15)
    inv = 255 - binary
    h, w = inv.shape
    horiz = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 25), 1)))
    vert = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, h // 30))))
    lines = cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((3, 3), np.uint8))
    if binarize:
        out = 255 - cv2.subtract(inv, lines)
    else:
        # keep grey levels (Tesseract binarizes itself) but paint ruling lines white and lift the background
        out = den.copy()
        out[lines > 0] = 255
        out = cv2.normalize(out, None, 0, 255, cv2.NORM_MINMAX)
    info = {"deskew_degrees": angle, "h_lines": _line_positions(horiz, 1, 0.35)}
    return Image.fromarray(out), info
