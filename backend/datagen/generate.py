"""Synthetic data generator for Nirmaan One (plan.md section 12, steps 1-4).

Usage:  python -m datagen.generate --seed 42 --n 3000 --out datagen/out

Everything produced here is SYNTHETIC. Names are sampled from generic lists, phone numbers
are random, Aadhaar-like numbers use the reserved fake prefix "00" (real Aadhaar never
starts with 0 or 1) and emails use example.* domains.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from . import names as N
from .truth_rules import eligible_programs

AS_OF = date(2025, 6, 30)
SNAPSHOT_2022 = date(2022, 6, 30)
EARLIEST = date(2017, 6, 1)

ARCHETYPES = [
    ("SA_ONLY", 0.38),
    ("SA_SD", 0.17),
    ("SA_SD_IH", 0.07),
    ("SD_ONLY", 0.14),
    ("SD_IH", 0.08),
    ("IH_ONLY", 0.04),
    ("SA_ELIGIBLE_SD", 0.08),
    ("SD_ELIGIBLE_IH", 0.04),
]

DEFAULT_RATES = {
    "name_variation": 0.35,
    "dob_error": 0.12,
    "phone_noise": 0.20,
    "guardian_variation": 0.25,
    "place_variation": 0.25,
    "gender_missing": 0.03,
    "education_inconsistent": 0.05,
    "married_name_change": 0.015,
    "duplicate_in_portal": 0.02,
    "junk_rows": 0.01,
}

# planted edge-case minimums at N=3000 (scaled for other N). Planted with a margin above 12.6.
PLANT = {"twins": 18, "siblings": 45, "name_groups": 36, "phone_changed": 70, "no_overlap": 30, "married": 18}


# ------------------------------------------------------------------ helpers


def age_on(dob: date, d: date) -> int:
    return d.year - dob.year - ((d.month, d.day) < (dob.month, dob.day))


def school_year_start(d: date) -> int:
    return d.year if d.month >= 6 else d.year - 1


def class_at(dob: date, d: date) -> int:
    """Class (grade) of a child on date d: age on June 1 of the school year minus 5."""
    sy = school_year_start(d)
    return age_on(dob, date(sy, 6, 1)) - 5


def add_months(d: date, m: int) -> date:
    y, mo = divmod(d.month - 1 + m, 12)
    year, month = d.year + y, mo + 1
    day = min(d.day, [31, 29 if year % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


def scaled(n_people: int, k: int) -> int:
    return max(2, math.ceil(k * n_people / 3000))


EDU_LABEL = {10: "SSLC", 11: "I PUC", 12: "PUC", 13: "Diploma", 15: "Graduate", 16: "Post-graduate", 111: "ITI"}


@dataclass
class Enrollment:
    program: str  # SA | SD | IH
    start: date
    exit: date | None
    status: str  # active | completed | dropped_out
    data: dict = field(default_factory=dict)
    edu: int = 0  # education ordinal recorded at the time (true)
    portal_ids: list = field(default_factory=list)


@dataclass
class Person:
    pid: str
    archetype: str
    gender: str
    region: str
    dob: date
    given: str = ""
    surname: str | None = None
    initial: str | None = None
    middle: str | None = None
    style: str = "given_surname"
    guardian: str = ""
    household: str | None = None
    twin_of: str | None = None
    district: str = ""
    village: str = ""
    guardian_phone: str = ""
    own_phone: str | None = None
    new_phone: str | None = None  # after a phone change
    phone_change_date: date | None = None
    work_phone: str | None = None  # no-contact-overlap trap
    email: str | None = None
    aadhaar: str | None = None
    married_surname: str | None = None
    marriage_date: date | None = None
    post_qual: int | None = None  # 12 / 111 (ITI) / 13 / 15 at SD/IH time
    enrollments: list[Enrollment] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    name_group: str | None = None

    def full_name(self, on: date | None = None) -> str:
        surname = self.surname
        if self.married_surname and on and self.marriage_date and on >= self.marriage_date:
            return f"{self.given} {self.married_surname}"
        if self.style == "single" or (self.style == "given_surname" and not surname):
            return self.given if not self.initial or self.style == "single" else f"{self.given} {self.initial}"
        if self.style == "initial_given":
            return f"{self.initial} {self.given}"
        if self.style == "given_initial":
            return f"{self.given} {self.initial}"
        if self.style == "given_middle_surname":
            return " ".join(x for x in [self.given, self.middle, surname] if x)
        return f"{self.given} {surname}"

    def age(self, on: date = AS_OF) -> int:
        return age_on(self.dob, on)


# ------------------------------------------------------------------ generator


class Generator:
    def __init__(self, seed: int = 42, n: int = 3000, as_of: date = AS_OF, rates: dict | None = None):
        self.rng = random.Random(seed)
        self.n = n
        self.as_of = as_of
        self.rates = {**DEFAULT_RATES, **(rates or {})}
        self.people: list[Person] = []
        self._phones: set[str] = set()
        self._ids: set[str] = set()
        self.records: dict[str, list[dict]] = defaultdict(list)  # file -> rows (canonical + noisy)
        self.truth_rows: list[dict] = []

    # ---------------- primitives
    def phone(self) -> str:
        while True:
            p = self.rng.choice("6789") + "".join(self.rng.choice("0123456789") for _ in range(9))
            if p not in self._phones and len(set(p)) > 3:
                self._phones.add(p)
                return p

    def uid(self, fmt) -> str:
        while True:
            v = fmt()
            if v not in self._ids:
                self._ids.add(v)
                return v

    def weighted(self, d: dict):
        r, acc = self.rng.random(), 0.0
        for k, w in d.items():
            acc += w
            if r <= acc:
                return k
        return list(d)[-1]

    def rand_date(self, a: date, b: date) -> date:
        if b <= a:
            return a
        return a + timedelta(days=self.rng.randint(0, (b - a).days))

    # ---------------- step 1: population
    def dob_for_age_range(self, lo: int, hi: int) -> date:
        age = self.rng.randint(lo, hi)
        latest = date(self.as_of.year - age, self.as_of.month, self.as_of.day)
        return latest - timedelta(days=self.rng.randint(0, 364))

    AGE_RANGES = {
        "SA_ONLY": (10, 17),
        "SA_SD": (17, 24),
        "SA_SD_IH": (19, 26),
        "SD_ONLY": (17, 30),
        "SD_IH": (19, 30),
        "IH_ONLY": (19, 30),
        "SA_ELIGIBLE_SD": (16, 19),
        "SD_ELIGIBLE_IH": (18, 28),
    }

    def build_population(self) -> None:
        counts = {a: int(round(w * self.n)) for a, w in ARCHETYPES}
        diff = self.n - sum(counts.values())
        counts["SA_ONLY"] += diff
        arche = [a for a, c in counts.items() for _ in range(c)]
        self.rng.shuffle(arche)
        for i, a in enumerate(arche):
            r = self.rng.random()
            gender = "M" if r < 0.49 else ("F" if r < 0.985 else "O")
            region = self.weighted(N.REGIONS)
            lo, hi = self.AGE_RANGES[a]
            self.people.append(Person(f"P{i + 1:05d}", a, gender, region, self.dob_for_age_range(lo, hi)))

    # ---------------- households
    def build_households(self) -> None:
        rng = self.rng
        n_twins = scaled(self.n, PLANT["twins"])
        pool = [p for p in self.people]
        rng.shuffle(pool)
        used: set[str] = set()
        hh = 0
        # twins: same archetype, same DOB, different first names
        by_arch = defaultdict(list)
        for p in pool:
            if p.archetype in ("SA_ONLY", "SA_SD", "SA_ELIGIBLE_SD"):
                by_arch[p.archetype].append(p)
        twins = 0
        for arch in ("SA_ONLY", "SA_ELIGIBLE_SD", "SA_SD"):
            lst = by_arch[arch]
            while twins < n_twins and len(lst) >= 2:
                a, b = lst.pop(), lst.pop()
                b.dob, b.region = a.dob, a.region
                hh += 1
                for x in (a, b):
                    x.household = f"H{hh:04d}"
                    used.add(x.pid)
                b.twin_of, a.twin_of = a.pid, b.pid
                a.tags.append("twin")
                b.tags.append("twin")
                twins += 1
        # siblings: ~25% of people in families of 2-3 with an age gap of 1-8 years
        target = int(0.25 * self.n)
        in_family = 2 * twins
        cands = [p for p in pool if p.pid not in used and p.archetype in (
            "SA_ONLY", "SA_SD", "SA_ELIGIBLE_SD", "SA_SD_IH", "SD_ONLY", "SD_ELIGIBLE_IH")]
        cands.sort(key=lambda p: p.dob)
        free = [p for p in cands]
        rng.shuffle(free)
        idx_free = {p.pid: p for p in free}
        for p in free:
            if in_family >= target:
                break
            if p.pid in used:
                continue
            size = 3 if rng.random() < 0.3 else 2
            members = [p]
            for q in cands:
                if len(members) == size:
                    break
                if q.pid in used or q is p or q in members:
                    continue
                gap = abs((q.dob - p.dob).days) / 365.25
                if 1.0 <= gap <= 8 and all(abs((q.dob - m.dob).days) > 300 for m in members):
                    members.append(q)
            if len(members) < 2:
                continue
            hh += 1
            for m in members:
                m.household = f"H{hh:04d}"
                m.region = p.region
                m.tags.append("sibling")
                used.add(m.pid)
            in_family += len(members)
        del idx_free

    # ---------------- names, places, contacts
    def pick_given(self, gender: str, region: str, avoid: set[str]) -> str:
        pool = (N.MALE_GIVEN if gender == "M" else N.FEMALE_GIVEN if gender == "F" else
                (N.MALE_GIVEN if self.rng.random() < 0.5 else N.FEMALE_GIVEN))[region]
        for _ in range(50):
            g = self.rng.choice(pool)
            if g.split()[0] not in avoid:
                return g
        return self.rng.choice(pool)

    def assign_identity(self) -> None:
        rng = self.rng
        households: dict[str, list[Person]] = defaultdict(list)
        for p in self.people:
            if p.household:
                households[p.household].append(p)
        districts = list(N.DISTRICTS)
        dweights = [0.26, 0.16, 0.15, 0.12, 0.11, 0.1, 0.1]

        def family_attrs(region: str) -> dict:
            g_given = rng.choice(N.GUARDIAN_GIVEN[region])
            surnames = N.SURNAMES[region]
            if region in ("kannada", "telugu", "tamil"):
                style = rng.choices(["initial_given", "given_initial", "given_surname", "single", "given_middle_surname"],
                                    [0.25, 0.25, 0.25 if surnames else 0, 0.15, 0.1 if surnames else 0])[0]
            else:
                style = rng.choices(["given_surname", "single", "given_middle_surname"], [0.7, 0.2, 0.1])[0]
            surname = rng.choice(surnames) if surnames else None
            if style in ("given_surname", "given_middle_surname") and not surname:
                style = "given_initial"
            district = rng.choices(districts, dweights)[0]
            village = rng.choice(N.DISTRICTS[district][1])
            guardian = g_given if rng.random() < 0.6 or not surname else f"{g_given} {surname}"
            return dict(style=style, surname=surname, initial=g_given[0], guardian=guardian, district=district,
                        village=village, guardian_phone=self.phone())

        for members in households.values():
            fa = family_attrs(members[0].region)
            taken: set[str] = set()
            for m in members:
                m.style, m.surname, m.initial, m.guardian = fa["style"], fa["surname"], fa["initial"], fa["guardian"]
                m.district, m.village, m.guardian_phone = fa["district"], fa["village"], fa["guardian_phone"]
                m.given = self.pick_given(m.gender, m.region, taken)
                taken.add(m.given.split()[0])
        for p in self.people:
            if p.household:
                continue
            fa = family_attrs(p.region)
            p.style, p.surname, p.initial, p.guardian = fa["style"], fa["surname"], fa["initial"], fa["guardian"]
            p.district, p.village, p.guardian_phone = fa["district"], fa["village"], fa["guardian_phone"]
            p.given = self.pick_given(p.gender, p.region, set())
            # ~4% sampled from the common-name list (collisions with replacement)
            if rng.random() < 0.04 and p.gender in "MF":
                p.given, p.style = rng.choice(N.COMMON_NAMES[p.gender]), "single"
        for p in self.people:
            if p.style == "given_middle_surname":
                p.middle = rng.choice(["Kumar", "Raj", "Prasad"]) if p.gender == "M" else rng.choice(["Kumari", "Devi", "Sri"])
            if p.age() >= 16:
                if rng.random() < 0.40:
                    p.own_phone = self.phone()
                if rng.random() < 0.35:
                    base = (p.given.split()[0] + (p.surname or p.initial or "")).lower()
                    p.email = f"{base}{rng.randint(1, 999)}@{rng.choice(N.EMAIL_DOMAINS)}"
            if rng.random() < 0.25:
                p.aadhaar = "00" + "".join(rng.choice("0123456789") for _ in range(10))

    def plant_name_groups(self) -> None:
        """Groups of unrelated people with identical / near-identical names in the same district."""
        rng = self.rng
        k = scaled(self.n, PLANT["name_groups"])
        singles = [p for p in self.people if not p.household and p.gender in "MF"]
        rng.shuffle(singles)
        g = 0
        i = 0
        while g < k and i + 3 < len(singles):
            size = 2 if rng.random() < 0.7 else 3
            grp = [singles[i]]
            for q in singles[i + 1:]:
                if len(grp) == size:
                    break
                if q.gender == grp[0].gender and q.name_group is None and abs((q.dob - grp[0].dob).days) > 400:
                    grp.append(q)
            i += 1
            if len(grp) < 2 or any(x.name_group for x in grp):
                continue
            g += 1
            name = rng.choice(N.COMMON_NAMES[grp[0].gender])
            for j, x in enumerate(grp):
                x.given, x.style, x.surname = name, "single", None
                x.district = grp[0].district
                x.village = rng.choice(N.DISTRICTS[x.district][1])
                x.name_group = f"G{g:03d}"
                x.tags.append("same_name")
                if j == 2:  # near-identical: initial appended
                    x.style = "given_initial"

    # ---------------- step 2: journeys
    def sa_enrollment(self, p: Person, kind: str) -> Enrollment:
        """kind: active | completed_hps | completed_hs | dropped | completed_hs_old"""
        rng = self.rng
        cls_now = class_at(p.dob, self.as_of)
        if kind == "active":
            c0 = rng.randint(max(1, min(cls_now, 10) - 3), max(1, min(cls_now, 10)))
            sy = school_year_start(self.as_of) - (min(cls_now, 10) - c0)
            start = date(sy, 6, rng.randint(1, 20))
            return Enrollment("SA", max(start, EARLIEST), None, "active", edu=min(cls_now, 10))
        end_class = 7 if kind == "completed_hps" else 10
        c0 = rng.randint(max(1, end_class - 4), end_class - 1) if end_class == 7 else rng.randint(8, 9)
        # school year in which the child is in class c
        sy_of = lambda c: p.dob.year + 5 + c + (1 if (p.dob.month, p.dob.day) > (6, 1) else 0)  # noqa: E731
        start = date(sy_of(c0), 6, rng.randint(1, 20))
        if kind == "dropped":
            c0 = rng.randint(5, 8)
            drop_c = rng.randint(c0, 9)
            start = date(sy_of(c0), 6, rng.randint(1, 20))
            exit_ = date(sy_of(drop_c) + (1 if rng.random() < 0.5 else 0), rng.randint(1, 5) if True else 1, rng.randint(1, 28))
            exit_ = max(exit_, start + timedelta(days=120))
            if exit_ > self.as_of:
                exit_ = self.as_of - timedelta(days=rng.randint(10, 200))
            return Enrollment("SA", max(start, EARLIEST), exit_, "dropped_out", edu=max(1, min(drop_c, class_at(p.dob, exit_))))
        exit_ = date(sy_of(end_class) + 1, 3, rng.randint(20, 31))
        if exit_ > self.as_of:
            exit_ = self.as_of - timedelta(days=rng.randint(30, 90))
        if start >= exit_:
            start = exit_ - timedelta(days=rng.randint(300, 700))
        return Enrollment("SA", max(start, EARLIEST), exit_, "completed", edu=end_class)

    def sd_enrollment(self, p: Person, after: date | None, status: str, certified: bool | None = None,
                      min_age: int = 16) -> Enrollment:
        rng = self.rng
        earliest = max(EARLIEST, date(p.dob.year + min_age, p.dob.month, min(p.dob.day, 28)))
        if after:
            earliest = max(earliest, after + timedelta(days=15))
        latest_start = self.as_of - timedelta(days=200 if status != "active" else 20)
        if status != "active":
            start = self.rand_date(earliest, min(latest_start, earliest + timedelta(days=730)) if after else latest_start)
        else:
            start = self.rand_date(max(earliest, self.as_of - timedelta(days=150)), self.as_of - timedelta(days=10))
        start = start.replace(day=1) if start.day > 1 else start
        if start < earliest:
            start = earliest
        course = rng.choice(list(N.COURSES))
        dur = rng.randint(3, 6)
        exit_ = add_months(start, dur) if status != "active" else None
        if status == "dropped_out":
            exit_ = start + timedelta(days=rng.randint(20, dur * 25))
        if exit_ and exit_ > self.as_of:
            exit_ = self.as_of - timedelta(days=5)
        cert = (rng.random() < 0.75) if certified is None else certified
        if status != "completed":
            cert = False
        score = rng.randint(55, 95) if status == "completed" else (rng.randint(20, 60) if status == "dropped_out" else None)
        batch = f"{N.COURSES[course]}-{start.year}-B{rng.randint(1, 30):02d}"
        return Enrollment("SD", start, exit_, status,
                          data={"course": course, "batch": batch, "certified": cert, "score": score})

    def ih_enrollment(self, p: Person, after: date | None, status: str, course: str | None) -> Enrollment:
        rng = self.rng
        earliest = max(EARLIEST, date(p.dob.year + 18, p.dob.month, min(p.dob.day, 28)))
        if after:
            earliest = max(earliest, after + timedelta(days=10))
        if status == "active":
            start = self.rand_date(max(earliest, self.as_of - timedelta(days=330)), self.as_of - timedelta(days=5))
        else:
            start = self.rand_date(earliest, min(self.as_of - timedelta(days=400), earliest + timedelta(days=365))
                                   if after else self.as_of - timedelta(days=400))
        if start > self.as_of - timedelta(days=5):
            start = self.as_of - timedelta(days=5)
        exit_ = None
        if status == "completed":
            exit_ = add_months(start, 12)
        elif status == "dropped_out":
            exit_ = start + timedelta(days=rng.randint(30, 300))
        if exit_ and exit_ > self.as_of:
            exit_ = self.as_of - timedelta(days=1)
            if exit_ < start:
                exit_ = start
        designation = rng.choice(N.DESIGNATIONS.get(course, N.DESIGNATIONS[None]))
        return Enrollment("IH", start, exit_, status, data={
            "employer": rng.choice(N.EMPLOYERS), "designation": designation,
            "salary_band": rng.choices(N.SALARY_BANDS, [0.1, 0.35, 0.3, 0.17, 0.08])[0],
        })

    def final_status(self) -> str:
        return self.rng.choices(["completed", "dropped_out", "active"], [0.65, 0.20, 0.15])[0]

    def post_qual(self, p: Person, on: date) -> int:
        a = age_on(p.dob, on)
        opts = [(10, 0.45), (12, 0.25), (111, 0.12), (13, 0.08), (15, 0.10)]
        if a < 18:
            opts = [(10, 0.8), (111, 0.2)]
        elif a < 21:
            opts = [(10, 0.4), (12, 0.35), (111, 0.15), (13, 0.10)]
        return self.rng.choices([o for o, _ in opts], [w for _, w in opts])[0]

    def build_journeys(self) -> None:
        rng = self.rng
        for p in self.people:
            a = p.archetype
            if a == "SA_ONLY":
                st = self.final_status()
                if st == "active" and class_at(p.dob, self.as_of) > 10:
                    st = "completed"
                if st == "active":
                    e = self.sa_enrollment(p, "active")
                elif st == "dropped_out":
                    e = self.sa_enrollment(p, "dropped")
                else:
                    # completed: primary school (class 7) or high school finished below the SD age bar
                    e = self.sa_enrollment(p, "completed_hps" if p.age() >= 16 or rng.random() < 0.6 else "completed_hs")
                    if e.edu == 10 and p.age() >= 16:
                        e = self.sa_enrollment(p, "completed_hps")
                p.enrollments = [e]
            elif a in ("SA_SD", "SA_SD_IH"):
                sa = self.sa_enrollment(p, "completed_hs")
                is_last = a == "SA_SD"
                st = self.final_status() if is_last else "completed"
                sd = self.sd_enrollment(p, sa.exit, st, certified=None if is_last else True)
                p.post_qual = self.post_qual(p, sd.start) if (sd.start - sa.exit).days > 600 else 10
                sd.edu = p.post_qual
                p.enrollments = [sa, sd]
                if a == "SA_SD_IH":
                    ih = self.ih_enrollment(p, sd.exit, self.final_status(), sd.data["course"])
                    ih.edu = sd.edu
                    p.enrollments.append(ih)
            elif a in ("SD_ONLY", "SD_IH"):
                is_last = a == "SD_ONLY"
                st = self.final_status() if is_last else "completed"
                sd = self.sd_enrollment(p, None, st, certified=None if is_last else True, min_age=17)
                sd.edu = self.post_qual(p, sd.start)
                p.enrollments = [sd]
                if a == "SD_IH":
                    ih = self.ih_enrollment(p, sd.exit, self.final_status(), sd.data["course"])
                    ih.edu = sd.edu
                    p.enrollments.append(ih)
            elif a == "IH_ONLY":
                ih = self.ih_enrollment(p, None, self.final_status(), None)
                ih.edu = rng.choice([12, 12, 13, 15, 15, 111])
                p.enrollments = [ih]
            elif a == "SA_ELIGIBLE_SD":
                kind = "completed_hs" if rng.random() < 0.85 else "completed_hs"
                sa = self.sa_enrollment(p, kind)
                p.enrollments = [sa]
            elif a == "SD_ELIGIBLE_IH":
                sd = self.sd_enrollment(p, None, "completed", certified=True, min_age=17)
                sd.edu = self.post_qual(p, sd.start)
                p.enrollments = [sd]
            # SA class recorded = class at exit / as_of
            for e in p.enrollments:
                if e.program == "SA":
                    e.data = self.sa_data(p, e)

    def sa_data(self, p: Person, e: Enrollment) -> dict:
        rng = self.rng
        v = p.village
        school = rng.choice(N.SCHOOLS).format(v=v)
        if p.region == "urdu" and rng.random() < 0.5:
            school = f"Govt Urdu School {v}"
        return {
            "school_name": school,
            "attendance_pct": round(rng.uniform(55, 98), 1) if e.status != "dropped_out" else round(rng.uniform(20, 70), 1),
            "annual_grade": rng.choice(["A+", "A", "B+", "B", "C"]) if e.status != "dropped_out" else rng.choice(["C", "D", "-"]),
        }

    # ---------------- planted traps that modify contacts / names
    def plant_contact_traps(self) -> None:
        rng = self.rng
        multi = [p for p in self.people if len(p.enrollments) >= 2]
        rng.shuffle(multi)
        # phone changed across portals; name + DOB (+ guardian) still agree
        k = scaled(self.n, PLANT["phone_changed"])
        cnt = 0
        for p in multi:
            if cnt >= k:
                break
            e1, e2 = p.enrollments[0], p.enrollments[1]
            if e2.program == "IH":
                continue  # IH has age only; keep these linkable by DOB-bearing records
            p.phone_change_date = e1.start + (e2.start - e1.start) / 2
            p.new_phone = self.phone()
            p.tags.append("phone_changed")
            cnt += 1
        # no overlapping contact fields: an IH record with a work phone and no email
        k = scaled(self.n, PLANT["no_overlap"])
        cnt = 0
        for p in multi:
            if cnt >= k:
                break
            if p.enrollments[-1].program != "IH" or "phone_changed" in p.tags:
                continue
            p.work_phone = self.phone()
            p.tags.append("no_contact_overlap")
            cnt += 1
        # married-name change (adult women with a later record)
        k = max(scaled(self.n, PLANT["married"]), int(self.rates["married_name_change"] * sum(
            1 for p in self.people if p.gender == "F" and p.age() >= 18)))
        cnt = 0
        for p in multi:
            if cnt >= k:
                break
            if p.gender != "F" or "no_contact_overlap" in p.tags:
                continue
            later = p.enrollments[-1]
            if age_on(p.dob, later.start) < 18:
                continue
            choices = [s for s in N.MARRIED_SURNAMES if s != p.surname]
            p.married_surname = rng.choice(choices)
            p.marriage_date = later.start - timedelta(days=rng.randint(30, 200))
            p.tags.append("married_name_change")
            cnt += 1

    # ---------------- step 3-4: per-portal records with noise
    def contact_phone_at(self, p: Person, on: date, program: str) -> str:
        base = p.guardian_phone
        if program != "SA" and p.own_phone and age_on(p.dob, on) >= 16:
            base = p.own_phone
        if p.new_phone and p.phone_change_date and on >= p.phone_change_date:
            return p.new_phone
        return base

    def noisy_name(self, name: str, kid: bool, gender: str) -> tuple[str, list[str]]:
        rng = self.rng
        tags = []
        if rng.random() >= self.rates["name_variation"]:
            return name, tags
        ops = rng.sample(["translit", "typo", "initials", "order", "honorific", "caps", "spaces", "middle_drop"],
                         rng.choice([1, 1, 1, 2]))
        toks = name.split()
        for op in ops:
            if op == "translit":
                toks = [translit(t, rng) for t in toks]
            elif op == "typo":
                i = rng.randrange(len(toks))
                toks[i] = typo(toks[i], rng)
            elif op == "initials" and len(toks) >= 2:
                i = len(toks) - 1 if rng.random() < 0.6 else 0
                if len(toks[i]) > 1:
                    toks[i] = toks[i][0] + ("." if rng.random() < 0.5 else "")
            elif op == "order" and len(toks) >= 2:
                toks = toks[-1:] + toks[:-1]
            elif op == "honorific":
                if kid:
                    h = "Master" if gender == "M" else "Kum."
                else:
                    h = rng.choice(["Mr", "Shri"]) if gender == "M" else rng.choice(["Ms", "Smt", "Kum."])
                toks = [h] + toks
            elif op == "caps":
                toks = [t.upper() for t in toks]
            elif op == "spaces":
                toks = [toks[0] + " "] + toks[1:]
            elif op == "middle_drop" and len(toks) >= 3:
                toks = [toks[0], toks[-1]]
            tags.append(f"name_{op}")
        return " ".join(toks), tags

    def noisy_guardian(self, g: str) -> tuple[str | None, list[str]]:
        rng = self.rng
        if rng.random() < 0.05:
            return None, ["guardian_missing"]
        if rng.random() >= self.rates["guardian_variation"]:
            return g, []
        toks = g.split()
        op = rng.choice(["translit", "typo", "so", "caps", "initial"])
        if op == "translit":
            toks = [translit(t, rng) for t in toks]
        elif op == "typo":
            toks[0] = typo(toks[0], rng)
        elif op == "so":
            toks = [rng.choice(["S/o", "D/o", "C/o"])] + toks
        elif op == "caps":
            toks = [t.upper() for t in toks]
        elif op == "initial" and len(toks) > 1:
            toks = [toks[0], toks[1][0]]
        return " ".join(toks), [f"guardian_{op}"]

    def noisy_dob(self, dob: date, on: date) -> tuple[object, list[str]]:
        """Returns a date, a 'YYYY' string or an 'NN yrs' age string."""
        rng = self.rng
        if rng.random() >= self.rates["dob_error"]:
            return dob, []
        op = rng.choice(["swap", "year", "day", "year_only", "age"])
        if op == "swap" and dob.day <= 12 and dob.day != dob.month:
            return date(dob.year, dob.day, dob.month), ["dob_swap"]
        if op == "year":
            try:
                return dob.replace(year=dob.year + rng.choice([-1, 1])), ["dob_year_off"]
            except ValueError:
                return dob, []
        if op == "day":
            return dob.replace(day=rng.choice([d for d in range(1, 29) if d != dob.day])), ["dob_wrong_day"]
        if op == "year_only":
            return str(dob.year), ["dob_year_only"]
        return f"{age_on(dob, on)} yrs", ["dob_age_only"]

    def fmt_phone(self, ph: str | None) -> tuple[object, list[str]]:
        rng = self.rng
        if not ph:
            return None, []
        r = rng.random()
        if r < self.rates["phone_noise"]:
            op = rng.choice(["fmt_plus", "fmt_zero", "missing", "typo", "fmt_plus"])
            if op == "fmt_plus":
                return f"+91 {ph[:5]} {ph[5:]}", ["phone_fmt"]
            if op == "fmt_zero":
                return f"0{ph[:5]}-{ph[5:]}", ["phone_fmt"]
            if op == "missing":
                return None, ["phone_missing"]
            i = rng.randrange(2, 10)
            d = str((int(ph[i]) + rng.randint(1, 9)) % 10)
            return ph[:i] + d + ph[i + 1:], ["phone_typo"]
        return ph, []

    def place(self, p: Person) -> tuple[str | None, str, list[str]]:
        rng = self.rng
        district, village, tags = p.district, p.village, []
        if rng.random() < self.rates["place_variation"]:
            district = rng.choice(N.DISTRICTS[p.district][0])
            if village in N.VILLAGE_VARIANTS and rng.random() < 0.6:
                village = rng.choice(N.VILLAGE_VARIANTS[village])
            tags.append("place_variant")
        if rng.random() < 0.08:
            village = None
            tags.append("village_missing")
        return village, district, tags

    def gender_out(self, g: str, style: str) -> str | None:
        if self.rng.random() < self.rates["gender_missing"]:
            return None
        if style == "MF":
            return {"M": "M", "F": "F", "O": "Other"}[g]
        if style == "boygirl":
            return {"M": "Boy", "F": "Girl", "O": "Other"}[g]
        return {"M": "Male", "F": "Female", "O": "Other"}[g]

    def edu_out(self, edu: int, portal: str) -> str:
        rng = self.rng
        if rng.random() < self.rates["education_inconsistent"]:
            edu = max(1, edu + rng.choice([-1, 1])) if edu <= 12 else edu
        if portal == "SA":
            roman = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
            e = max(1, min(edu, 12))
            return rng.choice([f"Class {e}", f"{e}th" if e > 3 else f"Class {e}", roman[e], f"{e} std"])
        if edu <= 9:
            return f"{edu}th"
        if edu == 10:
            return rng.choice(["SSLC", "10th Pass", "SSLC", "10th"])
        if edu == 11:
            return "I PUC"
        if edu == 12:
            return rng.choice(["PUC", "II PUC", "12th", "PUC"])
        if edu == 111:
            return "ITI"
        if edu == 13:
            return rng.choice(["Diploma", "Diploma (Mech)", "Diploma"])
        if edu == 15:
            return rng.choice(["B.Com", "BA", "B.Sc", "BCA", "Graduate"])
        return rng.choice(["M.Com", "MA", "MBA"])

    def make_records(self) -> None:
        rng = self.rng
        for p in self.people:
            for e in p.enrollments:
                if e.program == "SA":
                    sid = self.uid(lambda: f"SCH-{rng.randint(100000, 999999)}")
                    e.portal_ids.append(sid)
                    if e.start <= SNAPSHOT_2022:
                        self.emit_school(p, e, sid, "school_portal_2022.xlsx", SNAPSHOT_2022)
                    if e.exit is None or e.exit > SNAPSHOT_2022:
                        self.emit_school(p, e, sid, "school_portal_2024.csv", self.as_of)
                elif e.program == "SD":
                    cid = self.uid(lambda: f"SKL{rng.randint(10000, 99999)}")
                    e.portal_ids.append(cid)
                    f = "skills_portal_batchA.xlsx" if e.start < date(2023, 1, 1) else "skills_portal_batchB.csv"
                    self.emit_skills(p, e, cid, f)
                else:
                    ref = self.uid(lambda: f"IH-{e.start.year}-{rng.randint(1000, 9999)}")
                    e.portal_ids.append(ref)
                    self.emit_hiring(p, e, ref, "hiring_portal_2025.xlsx")
        self.add_duplicates()
        self.add_junk()

    def _truth(self, file: str, portal: str, rid: str, p: Person | None, tags: list[str]) -> None:
        self.truth_rows.append({"file": file, "portal": portal, "portal_record_id": rid,
                                "person_id": p.pid if p else "", "tags": ";".join(tags)})

    def emit_school(self, p: Person, e: Enrollment, sid: str, file: str, snap: date, extra_tags=()) -> None:
        tags = list(extra_tags)
        done = e.exit is not None and e.exit <= snap
        status = e.status if done else "active"
        cls = e.edu if done else max(1, min(class_at(p.dob, snap), 10))
        name, t = self.noisy_name(p.full_name(snap), True, p.gender)
        tags += t
        dob, t = self.noisy_dob(p.dob, snap)
        tags += t
        guardian, t = self.noisy_guardian(p.guardian)
        tags += t
        phone, t = self.fmt_phone(self.contact_phone_at(p, snap, "SA"))
        tags += t
        village, district, t = self.place(p)
        tags += t
        status_label = {"active": "Studying", "completed": "Passed Out", "dropped_out": "Dropout"}[status]
        row = {
            "Student ID": sid, "Student Name": name, "Gender (M/F)": self.gender_out(p.gender, "MF"),
            "DOB": dob, "Class": self.edu_out(cls, "SA"), "School Name": e.data["school_name"],
            "Father/Guardian Name": guardian, "Village": village, "District": district,
            "Guardian Mobile": phone, "Attendance %": e.data["attendance_pct"], "Annual Grade": e.data["annual_grade"],
            "Admission Date": e.start, "Programme Status": status_label, "Exit Date": e.exit if done else None,
            "Academic Year": f"{school_year_start(snap)}-{str(school_year_start(snap) + 1)[2:]}",
        }
        self.records[file].append(row)
        self._truth(file, "SCHOOL", sid, p, tags)

    def emit_skills(self, p: Person, e: Enrollment, cid: str, file: str, extra_tags=()) -> None:
        rng = self.rng
        tags = list(extra_tags)
        on = e.start
        name, t = self.noisy_name(p.full_name(on), age_on(p.dob, on) < 18, p.gender)
        tags += t
        dob, t = self.noisy_dob(p.dob, on)
        tags += t
        phone, t = self.fmt_phone(self.contact_phone_at(p, on, "SD"))
        tags += t
        village, district, t = self.place(p)
        tags += t
        guardian = None
        if age_on(p.dob, on) < 18:
            guardian, t = self.noisy_guardian(p.guardian)
            tags += t
        addr_parts = [f"#{rng.randint(1, 400)}", rng.choice(["Main Road", "2nd Cross", "Temple Street", "Near Bus Stand", "Ward 4"])]
        if village:
            addr_parts.append(village)
        addr_parts.append(f"{district} Dist" if rng.random() < 0.5 else district)
        aad = None
        if p.aadhaar and rng.random() < 0.7:
            aad = p.aadhaar if rng.random() < 0.5 else f"{p.aadhaar[:4]} {p.aadhaar[4:8]} {p.aadhaar[8:]}"
            tags.append("aadhaar")
        status_label = {"active": "Ongoing", "completed": "Completed", "dropped_out": "Dropped"}[e.status]
        email = p.email if p.email and rng.random() < 0.9 else None
        if email and rng.random() < 0.1:
            email = email.upper()
        row = {
            "Candidate ID": cid, "Full Name": name, "Sex": self.gender_out(p.gender, "full"), "Date of Birth": dob,
            "Mobile": phone, "Email": email, "Qualification": self.edu_out(e.edu, "SD"),
            "Course": e.data["course"], "Batch": e.data["batch"], "Certified (Y/N)": "Y" if e.data["certified"] else "N",
            "Score": e.data["score"], "Address": ", ".join(addr_parts), "Aadhaar": aad, "Guardian Name": guardian,
            "Batch Start": e.start, "Batch End": e.exit, "Status": status_label,
        }
        self.records[file].append(row)
        self._truth(file, "SKILLS", cid, p, tags)

    def emit_hiring(self, p: Person, e: Enrollment, ref: str, file: str, extra_tags=()) -> None:
        rng = self.rng
        tags = list(extra_tags) + ["age_only"]
        on = e.start
        name, t = self.noisy_name(p.full_name(on), False, p.gender)
        tags += t
        if p.work_phone:
            ph1, ph2, email = p.work_phone, None, None
        else:
            ph1 = self.contact_phone_at(p, on, "IH")
            ph2 = p.guardian_phone if (ph1 != p.guardian_phone and rng.random() < 0.3) else None
            email = p.email if p.email and rng.random() < 0.85 else None
        ph1, t = self.fmt_phone(ph1)
        tags += t
        # Hiring city: home district HQ, or Bengaluru for ~30% (people move for jobs)
        city = rng.choice(N.DISTRICTS[p.district][0])
        if rng.random() < 0.3:
            city = rng.choice(["Bangalore", "Bengaluru"])
            if p.district != "Bengaluru Urban":
                tags.append("moved_city")
        age = age_on(p.dob, on)
        status_label = {"active": "Active", "completed": "Retained 12M", "dropped_out": "Left"}[e.status]
        row = {
            "Applicant Ref": ref, "Name": name, "Age": age, "Gender": self.gender_out(p.gender, "full"),
            "Phone 1": ph1, "Phone 2": ph2, "Email": email, "Highest Education": self.edu_out(e.edu, "IH"),
            "Employer": e.data["employer"], "Designation": e.data["designation"], "Salary Band": e.data["salary_band"],
            "Date of Joining": e.start, "City": city, "Retention Status": status_label, "Exit Date": e.exit,
        }
        self.records[file].append(row)
        self._truth(file, "HIRING", ref, p, tags)

    def add_duplicates(self) -> None:
        """Same person registered twice in the same portal (new portal ID, slightly different details)."""
        rng = self.rng
        k = int(self.rates["duplicate_in_portal"] * sum(len(p.enrollments) for p in self.people))
        cands = [(p, e) for p in self.people for e in p.enrollments]
        rng.shuffle(cands)
        for p, e in cands[:k]:
            if e.program == "SA":
                sid = self.uid(lambda: f"SCH-{rng.randint(100000, 999999)}")
                e.portal_ids.append(sid)
                f = "school_portal_2024.csv" if (e.exit is None or e.exit > SNAPSHOT_2022) else "school_portal_2022.xlsx"
                self.emit_school(p, e, sid, f, self.as_of if f.endswith("csv") else SNAPSHOT_2022, ["duplicate_in_portal"])
            elif e.program == "SD":
                cid = self.uid(lambda: f"SKL{rng.randint(10000, 99999)}")
                e.portal_ids.append(cid)
                f = "skills_portal_batchA.xlsx" if e.start < date(2023, 1, 1) else "skills_portal_batchB.csv"
                self.emit_skills(p, e, cid, f, ["duplicate_in_portal"])
            else:
                ref = self.uid(lambda: f"IH-{e.start.year}-{rng.randint(1000, 9999)}")
                e.portal_ids.append(ref)
                self.emit_hiring(p, e, ref, "hiring_portal_2025.xlsx", ["duplicate_in_portal"])
            p.tags.append("duplicate_in_portal")

    def add_junk(self) -> None:
        rng = self.rng
        for file, rows in list(self.records.items()):
            k = max(1, int(self.rates["junk_rows"] * len(rows)))
            for i in range(k):
                kind = rng.choice(["blank_name", "test", "fake_phone"])
                template = dict(rng.choice(rows))
                key_id = list(template)[0]
                if "SCH" in str(template[key_id]):
                    rid = self.uid(lambda: f"SCH-{rng.randint(100000, 999999)}")
                    portal = "SCHOOL"
                elif str(template[key_id]).startswith("SKL"):
                    rid = self.uid(lambda: f"SKL{rng.randint(10000, 99999)}")
                    portal = "SKILLS"
                else:
                    rid = self.uid(lambda: f"IH-2025-{rng.randint(1000, 9999)}")
                    portal = "HIRING"
                template[key_id] = rid
                name_col = list(template)[1]
                phone_cols = [c for c in template if c in ("Guardian Mobile", "Mobile", "Phone 1")]
                if kind == "blank_name":
                    template[name_col] = rng.choice(["", " ", None])
                elif kind == "test":
                    template[name_col] = rng.choice(["TEST", "test test", "Dummy Entry", "xyz"])
                    for c in phone_cols:
                        template[c] = rng.choice(["9999999999", "1234567890", "0000000000"])
                else:
                    template[name_col] = rng.choice(["Asdf", "Sample Student", "NA"])
                    for c in phone_cols:
                        template[c] = rng.choice(["9999999999", "1111111111", "12345"])
                rows.insert(rng.randrange(len(rows) + 1), template)
                self._truth(file, portal, rid, None, ["junk", f"junk_{kind}"])

    # ---------------- outputs
    def run(self) -> None:
        self.build_population()
        self.build_households()
        self.assign_identity()
        self.plant_name_groups()
        self.build_journeys()
        self.plant_contact_traps()
        self.make_records()

    def write(self, out: Path, messy: bool = True) -> dict:
        out.mkdir(parents=True, exist_ok=True)
        (out / "truth").mkdir(exist_ok=True)
        (out / "portals").mkdir(exist_ok=True)
        (out / "config").mkdir(exist_ok=True)
        self.write_truth(out / "truth")
        for file, rows in sorted(self.records.items()):
            path = out / "portals" / file
            if file.endswith(".xlsx"):
                write_xlsx(path, rows, self.rng, title=TITLES[file], messy=messy)
            else:
                write_csv(path, rows, self.rng, title=TITLES[file], messy=messy, rename=CSV_RENAMES.get(file, {}))
        mappings = expected_mappings()
        (out / "config" / "column_mappings.json").write_text(json.dumps(mappings, indent=2))
        stats = self.edge_case_stats()
        (out / "truth" / "stats.json").write_text(json.dumps(stats, indent=2))
        (out / "README.md").write_text(readme(stats, self))
        return stats

    def write_truth(self, d: Path) -> None:
        with open(d / "persons.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["person_id", "full_name", "gender", "dob", "age_as_of", "guardian_name", "household_id", "twin_of",
                        "district", "village", "guardian_phone", "own_phone", "new_phone", "email", "aadhaar_synthetic",
                        "archetype", "programs", "eligible_for", "name_group", "tags", "as_of"])
            for p in self.people:
                w.writerow([p.pid, p.full_name(), p.gender, p.dob.isoformat(), p.age(), p.guardian, p.household or "",
                            p.twin_of or "", p.district, p.village, p.guardian_phone, p.own_phone or "", p.new_phone or "",
                            p.email or "", p.aadhaar or "", p.archetype,
                            ";".join(f"{e.program}:{e.status}" for e in p.enrollments),
                            ";".join(eligible_programs(truth_view(p), self.as_of)), p.name_group or "",
                            ";".join(sorted(set(p.tags))), self.as_of.isoformat()])
        with open(d / "source_to_person.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["file", "portal", "portal_record_id", "person_id", "tags"])
            w.writeheader()
            w.writerows(self.truth_rows)

    def edge_case_stats(self) -> dict:
        recs_by_person = Counter(r["person_id"] for r in self.truth_rows if r["person_id"])
        portals_by_person = defaultdict(set)
        for r in self.truth_rows:
            if r["person_id"]:
                portals_by_person[r["person_id"]].add(r["portal"])
        hh = defaultdict(list)
        for p in self.people:
            if p.household:
                hh[p.household].append(p)
        sib_pairs = twin_pairs = 0
        for members in hh.values():
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    if members[i].dob == members[j].dob:
                        twin_pairs += 1
                    else:
                        sib_pairs += 1
        groups = Counter(p.name_group for p in self.people if p.name_group)
        eligible = [p for p in self.people if eligible_programs(truth_view(p), self.as_of)]
        hiring_age_only_linked = sum(
            1 for p in self.people if any(e.program == "IH" for e in p.enrollments)
            and any(e.program in ("SA", "SD") for e in p.enrollments))
        return {
            "people": len(self.people),
            "source_records": len(self.truth_rows),
            "records_per_file": {f: len(r) for f, r in sorted(self.records.items())},
            "people_in_multiple_portals": sum(1 for v in portals_by_person.values() if len(v) > 1),
            "sibling_pairs": sib_pairs,
            "twin_pairs": twin_pairs,
            "same_name_groups": len(groups),
            "phone_changed_people": sum(1 for p in self.people if "phone_changed" in p.tags),
            "no_contact_overlap_people": sum(1 for p in self.people if "no_contact_overlap" in p.tags),
            "hiring_age_only_with_dob_record": hiring_age_only_linked,
            "married_name_changes": sum(1 for p in self.people if "married_name_change" in p.tags),
            "eligible_not_enrolled": len(eligible),
            "within_portal_duplicates": sum(1 for r in self.truth_rows if "duplicate_in_portal" in r["tags"]),
            "junk_rows": sum(1 for r in self.truth_rows if "junk" in r["tags"].split(";")),
            "archetypes": dict(Counter(p.archetype for p in self.people)),
            "max_records_per_person": max(recs_by_person.values()) if recs_by_person else 0,
            "as_of": self.as_of.isoformat(),
        }


def truth_view(p: Person) -> dict:
    """Noise-free view of a person used to compute the ground-truth eligibility label."""
    return {
        "dob": p.dob,
        "education": max([e.edu for e in p.enrollments] or [0]),
        "enrollments": [{"program": e.program, "status": e.status, "start": e.start, "exit": e.exit,
                         "certified": bool(e.data.get("certified"))} for e in p.enrollments],
    }


# ------------------------------------------------------------------ noise primitives

TRANSLIT = {
    "lakshmi": ["Laxmi", "Lakshmy", "Lakshmii"], "mohammed": ["Mohd", "Md", "Muhammad", "Mohamed"],
    "venkata": ["Venkat"], "srinivas": ["Shrinivas", "Sreenivas", "Srinivasa"], "shivakumar": ["Sivakumar", "Shivkumar"],
    "pooja": ["Puja"], "sowmya": ["Soumya"], "shwetha": ["Swetha", "Shweta"], "geetha": ["Gita", "Geeta"],
    "jyothi": ["Jyoti"], "harish": ["Hareesh"], "girish": ["Gireesh"], "praveen": ["Pravin", "Praveena"],
    "naveen": ["Navin"], "deepa": ["Dipa"], "basavaraj": ["Basavaraju"], "nagaraj": ["Nagaraju"],
    "mallikarjun": ["Mallikarjuna"], "raghavendra": ["Ragavendra"], "fathima": ["Fatima", "Fathimah"],
    "ayesha": ["Aisha", "Aysha"], "syed": ["Sayed", "Saiyad"], "rahman": ["Rehman"], "shabana": ["Sabana"],
    "nazia": ["Naziya"], "pavan": ["Pawan"], "kavitha": ["Kavita"], "savitha": ["Savita"], "shruthi": ["Shruti"],
    "sujatha": ["Sujata"], "anitha": ["Anita"], "sunitha": ["Sunita"], "ramesh": ["Ramesha"], "suresh": ["Suresha"],
    "manjunath": ["Manjunatha"], "krishnappa": ["Krishnapa"], "ramappa": ["Ramapa"], "venkatesh": ["Venkatesha"],
    "gowda": ["Gouda"], "shetty": ["Shetti"], "reddy": ["Reddi"], "kumar": ["Kumaar"], "devi": ["Devee"],
    "priya": ["Priyaa"], "divya": ["Dhivya"], "karthik": ["Karthick", "Kartik"], "vijay": ["Vijai"],
}


def translit(tok: str, rng: random.Random) -> str:
    low = tok.lower().strip(".")
    if low in TRANSLIT:
        out = rng.choice(TRANSLIT[low])
    else:
        out = tok
        for a, b in (("th", "t"), ("ee", "i"), ("oo", "u"), ("sh", "s"), ("v", "w")):
            if a in out.lower() and rng.random() < 0.5:
                i = out.lower().index(a)
                out = out[:i] + (b.upper() if out[i].isupper() else b) + out[i + len(a):]
                break
    return out


def typo(tok: str, rng: random.Random) -> str:
    if len(tok) < 4:
        return tok
    i = rng.randrange(1, len(tok) - 1)
    op = rng.choice(["swap", "drop", "dup"])
    if op == "swap":
        return tok[:i] + tok[i + 1] + tok[i] + tok[i + 2:]
    if op == "drop":
        return tok[:i] + tok[i + 1:]
    return tok[:i] + tok[i] + tok[i:]


# ------------------------------------------------------------------ writers

TITLES = {
    "school_portal_2022.xlsx": ["Nirmaan Foundation - School Adoption Programme", "Student register export (as of 30-06-2022)"],
    "school_portal_2024.csv": ["Nirmaan School Portal - Student Export", "Generated 30/06/2025"],
    "skills_portal_batchA.xlsx": ["Skills Portal: Candidate List - Batch A"],
    "skills_portal_batchB.csv": ["Skills Portal Candidate Export (Batch B)"],
    "hiring_portal_2025.xlsx": ["Impact Hiring - Applicant Tracker 2025", "Confidential - synthetic data"],
}

# The 2024 school CSV uses slightly different headers (exercises fuzzy header mapping)
CSV_RENAMES = {
    "school_portal_2024.csv": {"Student Name": "Name of Student", "Father/Guardian Name": "Father's Name",
                               "Guardian Mobile": "Parent Mobile No.", "Gender (M/F)": "Gender"},
}


def expected_mappings() -> dict:
    from_school = {
        "Student ID": "portal_record_id", "Student Name": "full_name", "Gender (M/F)": "gender", "DOB": "dob",
        "Class": "education", "School Name": "school_name", "Father/Guardian Name": "guardian_name", "Village": "village",
        "District": "district", "Guardian Mobile": "guardian_phone", "Attendance %": "attendance_pct",
        "Annual Grade": "annual_grade", "Admission Date": "start_date", "Programme Status": "status",
        "Exit Date": "exit_date", "Academic Year": "project_name",
    }
    school_2024 = {CSV_RENAMES["school_portal_2024.csv"].get(k, k): v for k, v in from_school.items()}
    skills = {
        "Candidate ID": "portal_record_id", "Full Name": "full_name", "Sex": "gender", "Date of Birth": "dob",
        "Mobile": "phone", "Email": "email", "Qualification": "education", "Course": "course", "Batch": "batch",
        "Certified (Y/N)": "certified", "Score": "score", "Address": "address", "Aadhaar": "aadhaar",
        "Guardian Name": "guardian_name", "Batch Start": "start_date", "Batch End": "exit_date", "Status": "status",
    }
    hiring = {
        "Applicant Ref": "portal_record_id", "Name": "full_name", "Age": "age", "Gender": "gender", "Phone 1": "phone",
        "Phone 2": "alt_phone", "Email": "email", "Highest Education": "education", "Employer": "employer",
        "Designation": "designation", "Salary Band": "salary_band", "Date of Joining": "start_date", "City": "city",
        "Retention Status": "status", "Exit Date": "exit_date",
    }
    return {
        "school_portal_2022.xlsx": {"portal": "SCHOOL", "mapping": from_school},
        "school_portal_2024.csv": {"portal": "SCHOOL", "mapping": school_2024},
        "skills_portal_batchA.xlsx": {"portal": "SKILLS", "mapping": skills},
        "skills_portal_batchB.csv": {"portal": "SKILLS", "mapping": skills},
        "hiring_portal_2025.xlsx": {"portal": "HIRING", "mapping": hiring},
    }


def _date_variants(v: date, rng: random.Random, col: str, csv_mode: bool):
    """Mixed date formats for spreadsheet messiness."""
    r = rng.random()
    if col == "Date of Birth":  # skills: mix of yyyy-mm-dd and dd-mm-yy
        return v.isoformat() if r < 0.55 else v.strftime("%d-%m-%y")
    if csv_mode:
        if r < 0.75:
            return v.strftime("%d/%m/%Y")
        if r < 0.9:
            return v.strftime("%d-%m-%Y")
        return v.isoformat()
    if r < 0.5:
        return datetime(v.year, v.month, v.day)  # real Excel date cell
    if r < 0.85:
        return v.strftime("%d/%m/%Y")
    if r < 0.95:
        return (v - date(1899, 12, 30)).days  # Excel serial stored as a number
    return v.strftime("%d-%m-%y")


PHONE_COLS = {"Guardian Mobile", "Mobile", "Phone 1", "Phone 2", "Parent Mobile No."}


def _cell(v, col, rng, csv_mode):
    if isinstance(v, date):
        return _date_variants(v, rng, col, csv_mode)
    if col in PHONE_COLS and isinstance(v, str) and v.isdigit() and len(v) == 10:
        r = rng.random()
        if not csv_mode and r < 0.35:
            return int(v)  # phone stored as a number
        if csv_mode and r < 0.012:
            return f"{float('91' + v):.5E}".replace("E+", "E+")  # scientific notation, digits lost
        if r < 0.05:
            return f"  {v} "
    if isinstance(v, str) and rng.random() < 0.03:
        return f" {v}  "
    return v


def write_xlsx(path: Path, rows: list[dict], rng: random.Random, title: list[str], messy: bool = True) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Export"
    headers = list(rows[0])
    r = 1
    if messy:
        for t in title:
            ws.cell(row=r, column=1, value=t)
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=min(6, len(headers)))
            r += 1
        r += 1  # blank row
    for c, h in enumerate(headers, 1):
        ws.cell(row=r, column=c, value=h)
    r += 1
    dcol = headers.index("District") + 1 if "District" in headers else None
    prev = None
    merges = 0
    for row in rows:
        if messy and rng.random() < 0.01:
            r += 1  # blank row inside the data
        for c, h in enumerate(headers, 1):
            ws.cell(row=r, column=c, value=_cell(row[h], h, rng, False) if messy else _plain(row[h]))
        # a few merged District cells where consecutive rows share the value
        if messy and dcol and prev and prev[0] == row.get("District") and row.get("District") and merges < 6 \
                and rng.random() < 0.15:
            ws.cell(row=r, column=dcol, value=None)
            ws.merge_cells(start_row=r - 1, start_column=dcol, end_row=r, end_column=dcol)
            merges += 1
            prev = None
        else:
            prev = (row.get("District"), r)
        r += 1
    if messy:
        r += 1
        ws.cell(row=r, column=1, value="Total")
        ws.cell(row=r, column=2, value=len(rows))
    wb.save(path)


def _plain(v):
    if isinstance(v, date):
        return v.isoformat()
    return v


def write_csv(path: Path, rows: list[dict], rng: random.Random, title: list[str], messy: bool = True,
              rename: dict | None = None) -> None:
    rename = rename or {}
    headers = [rename.get(h, h) for h in rows[0]]
    keys = list(rows[0])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if messy:
            for t in title:
                w.writerow([t] + [""] * (len(headers) - 1))
            w.writerow([])
        w.writerow(headers)
        for row in rows:
            if messy and rng.random() < 0.01:
                w.writerow([""] * len(headers))
            vals = []
            for k, h in zip(keys, headers):
                v = _cell(row[k], h, rng, True) if messy else _plain(row[k])
                vals.append("" if v is None else v)
            w.writerow(vals)
        if messy:
            w.writerow([])
            w.writerow([f"Total records: {len(rows)}"] + [""] * (len(headers) - 1))


# ------------------------------------------------------------------ README


def readme(stats: dict, g: Generator) -> str:
    targets = {
        "sibling_pairs": 40, "twin_pairs": 15, "same_name_groups": 30, "phone_changed_people": 60,
        "no_contact_overlap_people": 25, "hiring_age_only_with_dob_record": 20, "married_name_changes": 15,
        "eligible_not_enrolled": 100,
    }
    lines = [
        "# Synthetic data for Nirmaan One",
        "",
        "> **ALL DATA IN THIS FOLDER IS SYNTHETIC.** Names are sampled from generic lists, phone numbers are random,",
        "> Aadhaar-like numbers start with the reserved fake prefix `00` (real Aadhaar never starts with 0 or 1)",
        "> and emails use `example.*` domains. Nothing here describes a real person.",
        "",
        f"Generated with `python -m datagen.generate --seed <seed> --n {g.n}`. Timeline as of **{g.as_of.isoformat()}**.",
        "",
        "## Files",
        "",
        "| File | What it is |",
        "|---|---|",
        "| `truth/persons.csv` | Ground-truth people (never loaded into the app DB). `eligible_for` is the true next-stage label, `tags` lists planted traps. |",
        "| `truth/source_to_person.csv` | Every portal row -> true `person_id` (blank for junk rows) with per-record noise tags. Evaluation only. |",
        "| `truth/stats.json` | Counts of people, records and planted edge cases. |",
        "| `portals/school_portal_2022.xlsx` | School Portal snapshot as of 2022-06-30 (title rows, merged cells, Excel date cells and serials, numeric phones, totals row). |",
        "| `portals/school_portal_2024.csv` | School Portal export as of the timeline date. Students active in 2022 re-appear with the **same Student ID** and an updated status. Uses different headers (`Name of Student`, `Father's Name`, `Parent Mobile No.`). |",
        "| `portals/skills_portal_batchA.xlsx` | Skills Portal, batches starting before 2023. |",
        "| `portals/skills_portal_batchB.csv` | Skills Portal, batches from 2023. Some phones in scientific notation (unrecoverable -> invalid phone warning). |",
        "| `portals/hiring_portal_2025.xlsx` | Hiring Portal. Age only (no DOB), no guardian, no village; `City` is the work location. |",
        "| `scans/forms/*.png`, `scans/registers/*.png` | Scanned paper records (see `datagen/scans.py`). |",
        "| `scans/ocr_ground_truth.json` | Expected extraction per image (MockOcrEngine + OCR accuracy test). |",
        "| `config/column_mappings.json` | Expected header -> canonical field mapping per file. |",
        "",
        "## Portal schemas",
        "",
        "- **School Portal**: `Student ID` (`SCH-` + 6 digits), name, `Gender (M/F)`, `DOB` (dd/mm/yyyy, Excel dates/serials), `Class`, school, father/guardian, village, district, guardian mobile, attendance, grade, admission date, status (`Studying`/`Passed Out`/`Dropout`), exit date, academic year. No email, own phone or Aadhaar.",
        "- **Skills Portal**: `Candidate ID` (`SKL` + 5 digits), name, sex, DOB (`yyyy-mm-dd` and `dd-mm-yy` mixed), mobile, email, qualification, course, batch, certified, score, free-text address, Aadhaar (sometimes), guardian name (under-18s only), batch start/end, status (`Ongoing`/`Completed`/`Dropped`).",
        "- **Hiring Portal**: `Applicant Ref` (`IH-YYYY-NNNN`), name, **age**, gender, phone 1/2, email, highest education, employer, designation, salary band, date of joining, city, retention status (`Active`/`Retained 12M`/`Left`), exit date.",
        "",
        "## Record counts",
        "",
        "| File | Rows |",
        "|---|---|",
    ]
    for f, c in stats["records_per_file"].items():
        lines.append(f"| {f} | {c} |")
    lines += [
        "",
        f"People: **{stats['people']}**, source rows: **{stats['source_records']}**, people in 2+ portals: **{stats['people_in_multiple_portals']}**.",
        "",
        "## Planted edge cases (section 12.6)",
        "",
        "| # | Edge case | Required | Planted | How to find it in truth |",
        "|---|---|---|---|---|",
    ]
    rows = [
        (1, "Sibling pairs (same guardian, phone, village; different name and DOB) that must NOT merge", "sibling_pairs", "`persons.csv` same `household_id`, different `dob`"),
        (1, "Twin pairs (same guardian, phone, village and DOB) that must NOT merge", "twin_pairs", "`twin_of` column / tag `twin`"),
        (2, "Groups of unrelated people with identical or near-identical names in the same district", "same_name_groups", "`name_group` column / tag `same_name`"),
        (3, "People whose phone changed across portals (name + DOB + guardian still agree)", "phone_changed_people", "tag `phone_changed`, `new_phone` column"),
        (4, "People with no overlapping contact fields across portals (only name, age, place connect them)", "no_contact_overlap_people", "tag `no_contact_overlap`"),
        (5, "Hiring records with age only whose school/skills record has an exact DOB", "hiring_age_only_with_dob_record", "every hiring row is tagged `age_only`"),
        (6, "Married-name changes (surname differs in later portals)", "married_name_changes", "tag `married_name_change`"),
        (7, "People eligible for the next stage and not yet enrolled", "eligible_not_enrolled", "`eligible_for` column"),
    ]
    for num, desc, key, how in rows:
        req = targets[key]
        if g.n != 3000:
            req = max(2, math.ceil(req * g.n / 3000))
        lines.append(f"| {num} | {desc} | {req} | {stats[key]} | {how} |")
    lines += [
        "",
        "## Other noise (per record, probabilistic)",
        "",
        "- Name variation (35%): transliteration variants (Lakshmi/Laxmi, Mohammed/Mohd/Md, ...), typos, initials, token order swap, honorifics (Kum., Smt, Master), ALL CAPS, extra spaces, middle name dropped. Tags `name_*`.",
        "- DOB errors (12%): day/month swapped, year off by one, wrong day, year only, or replaced by an age (`15 yrs`). Tags `dob_*`.",
        "- Phone noise (20%): `+91 98450 12345` / `098450-12345` formatting, missing, one-digit typo. Tags `phone_*`.",
        "- Guardian name variation (25%) incl. `S/o` prefixes, and missing (5%).",
        "- Place spelling variants (25%: Mysuru/Mysore, Bengaluru/Bangalore, Tumkur/Tumakuru, village variants) and village omitted (8%).",
        "- Gender missing (3%), education inconsistent (5%).",
        f"- Duplicates within a portal ({stats['within_portal_duplicates']} rows, tag `duplicate_in_portal`): same person, new portal ID, re-drawn noise.",
        f"- Junk rows ({stats['junk_rows']} rows, tag `junk`): blank names, test entries, fake phones (`9999999999`, `1234567890`).",
        "- Spreadsheet messiness: title rows above the header, blank rows, merged title and District cells, trailing totals row, phones stored as numbers / scientific notation, mixed date formats, stray whitespace.",
        "",
        "## Journey archetypes",
        "",
        "| Archetype | People |",
        "|---|---|",
    ]
    for a, c in sorted(stats["archetypes"].items()):
        lines.append(f"| {a} | {c} |")
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--out", default="datagen/out")
    ap.add_argument("--as-of", default=AS_OF.isoformat())
    ap.add_argument("--no-messiness-files", action="store_true", help="write clean files (fixtures)")
    args = ap.parse_args(argv)
    g = Generator(seed=args.seed, n=args.n, as_of=date.fromisoformat(args.as_of))
    g.run()
    stats = g.write(Path(args.out), messy=not args.no_messiness_files)
    print(json.dumps({k: v for k, v in stats.items() if k not in ("archetypes",)}, indent=2))


if __name__ == "__main__":
    main()
