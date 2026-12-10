"""Indian-name normalizer (plan section 7, names).

`name_features(raw)` returns everything the matcher needs:
  clean           lowercase, honorifics/noise removed, punctuation stripped
  tokens          clean tokens in original order
  canon           canonical token forms (transliteration variants collapsed)
  full            canonical tokens longer than one character
  initials        single-letter tokens
  sorted_key      canonical tokens sorted and joined (the "sorted-token key")
  phonetic        Double Metaphone codes per full token (primary + secondary)
  display         a tidy title-case display form
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from metaphone import doublemetaphone

HONORIFICS = {
    "mr", "mrs", "ms", "miss", "smt", "shri", "shree", "kum", "km", "dr", "master", "mast", "late", "baby", "thiru",
    "thirumathi",
}
# Honorific tokens only stripped when they are the first token (they can be real name parts elsewhere)
LEADING_ONLY = {"master", "baby"}
NOISE_RE = re.compile(r"\b(?:s|d|w|c)\s*/\s*o\b\.?|\bson of\b|\bdaughter of\b|\bwife of\b|\bcare of\b", re.I)
JUNK_TOKENS = {"test", "dummy", "sample", "asdf", "xyz", "na", "n/a", "none", "null", "abc", "student", "testing", "nil", "xxx"}

# Explicit transliteration variants -> canonical form. Prefix forms only for Venkata (Venkatesh is a different name).
VARIANTS = {
    "mohd": "mohammed", "md": "mohammed", "muhammad": "mohammed", "mohamed": "mohammed", "mohammad": "mohammed",
    "muhammed": "mohammed", "mohamad": "mohammed",
    "laxmi": "lakshmi", "lakshmy": "lakshmi", "lakshmii": "lakshmi", "laksmi": "lakshmi", "luxmi": "lakshmi",
    "venkat": "venkata", "venkta": "venkata",
    "kishan": "krishna",  # flagged variant pair (Krishnan is a separate name and is not mapped)
    "sreenivas": "srinivas", "shrinivas": "srinivas", "srinivasa": "srinivas", "sreenivasa": "srinivas",
    "syed": "sayed", "saiyad": "sayed", "sayyed": "sayed", "rehman": "rahman", "aisha": "ayesha", "aysha": "ayesha",
    "fatima": "fathima", "fathimah": "fathima",
}

# Phonetic-style simplifications applied in order (ee<->i, oo<->u, th<->t, sh<->s, v<->w, double letters ...)
_SIMPLIFY = [
    (re.compile(r"ee"), "i"),
    (re.compile(r"oo"), "u"),
    (re.compile(r"(.)\1+"), r"\1"),  # double letters
    (re.compile(r"ou"), "u"),
    (re.compile(r"th"), "t"),
    (re.compile(r"dh"), "d"),
    (re.compile(r"bh"), "b"),
    (re.compile(r"kh"), "k"),
    (re.compile(r"gh"), "g"),
    (re.compile(r"ph"), "f"),
    (re.compile(r"sh"), "s"),
    (re.compile(r"ck"), "k"),
    (re.compile(r"w"), "v"),
    (re.compile(r"z"), "j"),
    (re.compile(r"y$"), "i"),
    (re.compile(r"(?<=[a-z]{3})[aeu]$"), ""),  # trailing vowel: Manjunatha/Manjunath, Nagaraju/Nagaraj
    (re.compile(r"(.)\1+"), r"\1"),
]


def _ascii(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


@lru_cache(maxsize=200_000)
def canon_token(tok: str) -> str:
    t = VARIANTS.get(tok, tok)
    if len(t) <= 1:
        return t
    for rx, rep in _SIMPLIFY:
        t = rx.sub(rep, t)
    return VARIANTS.get(t, t)


@lru_cache(maxsize=200_000)
def phonetic(tok: str) -> tuple[str, ...]:
    p, s = doublemetaphone(tok)
    return tuple(c for c in (p, s) if c)


def clean_name(raw) -> str:
    if raw is None:
        return ""
    s = _ascii(str(raw)).lower()
    s = NOISE_RE.sub(" ", s)
    s = re.sub(r"[^a-z\s]", " ", s)  # punctuation & digits -> space (K.Ravi -> k ravi)
    toks = s.split()
    out = []
    for i, t in enumerate(toks):
        if t in HONORIFICS or t.rstrip(".") in HONORIFICS:
            if t in LEADING_ONLY and i > 0:
                out.append(t)
            continue
        out.append(t)
    return " ".join(out)


def is_junk_name(clean: str) -> bool:
    toks = clean.split()
    return not toks or all(t in JUNK_TOKENS for t in toks) or (len(toks) == 1 and len(toks[0]) <= 1)


def name_features(raw) -> dict:
    clean = clean_name(raw)
    tokens = clean.split()
    canon = [canon_token(t) for t in tokens]
    full = [c for c in canon if len(c) > 1]
    initials = [c for c in canon if len(c) == 1]
    ph: list[list[str]] = [list(phonetic(c)) for c in full]
    return {
        "clean": clean,
        "tokens": tokens,
        "canon": canon,
        "full": full,
        "initials": initials,
        "sorted_key": " ".join(sorted(canon)),
        "phonetic": ph,
        "display": " ".join(t.upper() if len(t) == 1 else t.capitalize() for t in tokens),
    }


def name_key(raw) -> str:
    """Compact search key used for the beneficiary name index."""
    return name_features(raw)["sorted_key"]
