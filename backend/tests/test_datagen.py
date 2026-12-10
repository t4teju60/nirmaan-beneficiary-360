"""Milestone 1: the synthetic data generator is deterministic and plants every edge case (plan 12.6)."""
import csv
import hashlib
import json

import pytest
from openpyxl import load_workbook

from datagen.generate import Generator

REQUIRED = {
    "sibling_pairs": 40, "twin_pairs": 15, "same_name_groups": 30, "phone_changed_people": 60,
    "no_contact_overlap_people": 25, "hiring_age_only_with_dob_record": 20, "married_name_changes": 15,
    "eligible_not_enrolled": 100,
}


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    out = tmp_path_factory.mktemp("full")
    g = Generator(seed=42, n=3000)
    g.run()
    stats = g.write(out)
    return out, stats


def _digest(path):
    return hashlib.md5(path.read_bytes()).hexdigest()


def test_deterministic(tmp_path, full):
    out, _ = full
    g = Generator(seed=42, n=3000)
    g.run()
    g.write(tmp_path)
    for f in ("truth/persons.csv", "truth/source_to_person.csv", "portals/school_portal_2024.csv"):
        assert _digest(out / f) == _digest(tmp_path / f), f


def test_different_seed_differs(tmp_path):
    g = Generator(seed=7, n=200)
    g.run()
    g.write(tmp_path)
    g2 = Generator(seed=8, n=200)
    g2.run()
    g2.write(tmp_path / "b")
    assert _digest(tmp_path / "truth/persons.csv") != _digest(tmp_path / "b/truth/persons.csv")


@pytest.mark.parametrize("key,minimum", sorted(REQUIRED.items()))
def test_edge_case_counts(full, key, minimum):
    _, stats = full
    assert stats[key] >= minimum, (key, stats[key])


def test_all_outputs_exist(full):
    out, _ = full
    for f in ["truth/persons.csv", "truth/source_to_person.csv", "portals/school_portal_2022.xlsx",
              "portals/school_portal_2024.csv", "portals/skills_portal_batchA.xlsx", "portals/skills_portal_batchB.csv",
              "portals/hiring_portal_2025.xlsx", "config/column_mappings.json", "README.md"]:
        assert (out / f).exists(), f
    readme = (out / "README.md").read_text()
    assert "SYNTHETIC" in readme and "Planted edge cases" in readme


def test_truth_covers_every_row(full):
    out, stats = full
    rows = list(csv.DictReader(open(out / "truth/source_to_person.csv")))
    assert len(rows) == stats["source_records"]
    assert sum(stats["records_per_file"].values()) == len(rows)
    keys = {(r["portal"], r["portal_record_id"]) for r in rows}
    # a portal id maps to exactly one person (re-exports of the same Student ID agree)
    owner = {}
    for r in rows:
        k = (r["portal"], r["portal_record_id"])
        assert owner.setdefault(k, r["person_id"]) == r["person_id"]
    assert len(keys) <= len(rows)


def test_synthetic_aadhaar_prefix(full):
    out, _ = full
    for r in csv.DictReader(open(out / "truth/persons.csv")):
        if r["aadhaar_synthetic"]:
            assert r["aadhaar_synthetic"].startswith("00") and len(r["aadhaar_synthetic"]) == 12


def test_xlsx_is_messy_and_headers_match_mapping(full):
    out, _ = full
    mappings = json.loads((out / "config/column_mappings.json").read_text())
    ws = load_workbook(out / "portals/school_portal_2022.xlsx").active
    assert ws.merged_cells.ranges, "expected merged cells"
    assert str(ws.cell(1, 1).value).startswith("Nirmaan"), "expected a title row above the header"
    header_row = [c.value for c in ws[4]]
    assert set(h for h in header_row if h) == set(mappings["school_portal_2022.xlsx"]["mapping"])
    with open(out / "portals/school_portal_2024.csv") as f:
        lines = list(csv.reader(f))
    assert lines[-1][0].startswith("Total records")
    assert set(lines[3]) == set(mappings["school_portal_2024.csv"]["mapping"])


def test_fixture_set_scales(tmp_path):
    g = Generator(seed=42, n=200)
    g.run()
    stats = g.write(tmp_path)
    assert stats["people"] == 200
    assert stats["twin_pairs"] >= 2 and stats["same_name_groups"] >= 2 and stats["eligible_not_enrolled"] >= 7
