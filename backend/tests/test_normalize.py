"""Milestone 3: table-driven tests for every normalization variant in plan section 7."""
from datetime import date, datetime

import pytest

from app.normalize import (
    canon_token, clean_name, extract_state_from_address, infer_state_for_district, is_junk_name, mask_email, mask_phone,
    name_features, normalize_aadhaar, normalize_bool, normalize_district, normalize_education, normalize_email,
    normalize_gender, normalize_phone, normalize_record, normalize_state, normalize_status, normalize_village,
    parse_address, parse_date, parse_dob, same_village,
)
from app.normalize.contact import hash_aadhaar


# ---------------------------------------------------------------- names
@pytest.mark.parametrize("raw,expected", [
    ("Mr. Ravi Kumar", "ravi kumar"),
    ("Smt Lakshmi Devi", "lakshmi devi"),
    ("SHRI  Manjunath", "manjunath"),
    ("Kum. Kavya", "kavya"),
    ("Dr Anil", "anil"),
    ("Master Rahul", "rahul"),
    ("K. Ravi Kumar", "k ravi kumar"),
    ("Ravi Kumar K", "ravi kumar k"),
    ("Ravi s/o Krishnappa", "ravi krishnappa"),
    ("Lakshmi D/O Ramappa", "lakshmi ramappa"),
    ("Ayesha w/o  Imran", "ayesha imran"),
    ("  ravi   KUMAR  ", "ravi kumar"),
    ("Ravi-Kumar", "ravi kumar"),
    ("K.RAVI", "k ravi"),
    ("Ravi Master", "ravi master"),  # leading-only honorific kept elsewhere
    (None, ""),
    ("", ""),
])
def test_clean_name(raw, expected):
    assert clean_name(raw) == expected


@pytest.mark.parametrize("a,b", [
    ("Mohammed", "Mohd"), ("Mohammed", "Md"), ("Mohammed", "Muhammad"), ("Mohammed", "Mohamed"),
    ("Lakshmi", "Laxmi"), ("Lakshmi", "Lakshmy"),
    ("Venkata", "Venkat"),
    ("Krishna", "Kishan"),
    ("Geetha", "Geeta"),       # th <-> t
    ("Sreenivas", "Srinivas"), # ee <-> i
    ("Pooja", "Puja"),         # oo <-> u
    ("Shwetha", "Swetha"),     # sh <-> s
    ("Pavan", "Pawan"),        # v <-> w
    ("Krishnappa", "Krishnapa"),  # double letters
    ("Manjunath", "Manjunatha"),
    ("Basavaraj", "Basavaraju"),
    ("Syed", "Sayed"), ("Fathima", "Fatima"), ("Ayesha", "Aisha"),
])
def test_transliteration_variants_collapse(a, b):
    assert canon_token(a.lower()) == canon_token(b.lower())


@pytest.mark.parametrize("a,b", [("Venkatesh", "Venkata"), ("Krishna", "Krishnan"), ("Ravi", "Rahul")])
def test_distinct_names_do_not_collapse(a, b):
    assert canon_token(a.lower()) != canon_token(b.lower())


def test_name_features():
    f = name_features("K. Ravi Kumar")
    assert f["initials"] == ["k"]
    assert f["full"] == [canon_token("ravi"), canon_token("kumar")]
    assert f["sorted_key"] == " ".join(sorted(f["canon"]))
    assert all(f["phonetic"]) and f["display"] == "K Ravi Kumar"
    assert name_features("Ravi Kumar K")["sorted_key"] == f["sorted_key"]


@pytest.mark.parametrize("raw,junk", [("TEST", True), ("test test", True), ("Sample Student", True), ("Asdf", True),
                                      ("x", True), ("", True), ("Ravi", False), ("Test Ravi", False)])
def test_junk_names(raw, junk):
    assert is_junk_name(clean_name(raw)) is junk


# ---------------------------------------------------------------- phones
@pytest.mark.parametrize("raw,expected,warn", [
    ("9845012345", "9845012345", None),
    ("+91 98450 12345", "9845012345", None),
    ("+91-9845012345", "9845012345", None),
    ("098450-12345", "9845012345", None),
    ("919845012345", "9845012345", None),
    (9845012345, "9845012345", None),
    (9845012345.0, "9845012345", None),
    ("  98450 12345 ", "9845012345", None),
    ("9.845012345E+09", "9845012345", None),
    ("9.19845E+11", None, "phone_scientific_notation_digits_lost"),
    ("5845012345", None, "phone_invalid"),
    ("12345", None, "phone_invalid"),
    ("9999999999", None, "phone_fake"),
    ("1234567890", None, "phone_invalid"),
    ("9898989898", None, "phone_fake"),
    ("0000000000", None, "phone_invalid"),
    (None, None, None),
    ("", None, None),
    (float("nan"), None, None),
    ("0091 98450 12345 99", None, None),
])
def test_phone(raw, expected, warn):
    got, warnings = normalize_phone(raw)
    if raw == "0091 98450 12345 99":
        assert "phone_truncated_to_last_10" in warnings
        return
    assert got == expected
    if warn:
        assert warn in warnings


# ---------------------------------------------------------------- email
@pytest.mark.parametrize("raw,expected", [
    ("Ravi.K@Example.com ", "ravi.k@example.com"),
    ("RAVI@EXAMPLE.IN", "ravi@example.in"),
    ("not-an-email", None),
    ("a@b", None),
    (None, None),
    ("", None),
])
def test_email(raw, expected):
    assert normalize_email(raw)[0] == expected


# ---------------------------------------------------------------- dates
@pytest.mark.parametrize("raw,expected", [
    ("05/03/2008", date(2008, 3, 5)),
    ("05-03-2008", date(2008, 3, 5)),
    ("05.03.2008", date(2008, 3, 5)),
    ("2008-03-05", date(2008, 3, 5)),
    ("05-03-08", date(2008, 3, 5)),
    ("17-11-97", date(1997, 11, 17)),
    ("03/25/2008", date(2008, 3, 25)),  # month-first detected
    (39512, date(2008, 3, 5)),           # Excel serial
    (39512.0, date(2008, 3, 5)),
    ("39512", date(2008, 3, 5)),
    (datetime(2008, 3, 5), date(2008, 3, 5)),
    (date(2008, 3, 5), date(2008, 3, 5)),
    ("2008-03-05 00:00:00", date(2008, 3, 5)),
    ("5 Mar 2008", date(2008, 3, 5)),
    ("05-March-2008", date(2008, 3, 5)),
    ("31/02/2008", None),
    ("garbage", None),
    (None, None),
    ("", None),
])
def test_parse_date(raw, expected):
    assert parse_date(raw)[0] == expected


def test_parse_dob_precisions():
    ref = date(2024, 6, 1)
    assert parse_dob("05/03/2008", ref)["precision"] == "exact"
    y = parse_dob("2008", ref)
    assert y["precision"] == "year" and y["birth_year"] == 2008
    assert parse_dob(2008, ref)["precision"] == "year"
    a = parse_dob("15 yrs", ref)
    assert a["precision"] == "age_only" and a["age"] == 15 and a["birth_year"] in (2008, 2009)
    assert parse_dob("Age 15", ref)["precision"] == "age_only"
    assert parse_dob("15", ref)["precision"] == "age_only"
    assert parse_dob(15, ref)["precision"] == "age_only"
    assert parse_dob("15 years old", ref)["age"] == 15
    assert parse_dob("2030-01-01", ref)["dob"] is None
    assert "dob_out_of_range" in parse_dob("2030-01-01", ref)["warnings"]
    assert parse_dob("rubbish", ref)["dob"] is None
    assert parse_dob(None)["dob"] is None
    assert "age_invalid" in parse_dob("0 yrs", ref)["warnings"]


# ---------------------------------------------------------------- gender / education / status
@pytest.mark.parametrize("raw,expected", [
    ("M", "M"), ("Male", "M"), ("boy", "M"), ("F", "F"), ("Female", "F"), ("Girl", "F"), ("Other", "O"),
    ("O", "O"), ("Transgender", "O"), ("x", None), (None, None),
])
def test_gender(raw, expected):
    assert normalize_gender(raw) == expected


@pytest.mark.parametrize("raw,ordinal", [
    ("Class 7", 7), ("7th", 7), ("VII", 7), ("7 std", 7), ("X", 10), ("Class 10", 10), ("SSLC", 10),
    ("10th Pass", 10), ("I PUC", 11), ("1st PUC", 11), ("PUC", 12), ("II PUC", 12), ("12th", 12), ("ITI", 11),
    ("Diploma", 13), ("Diploma (Mech)", 13), ("B.Com", 15), ("BA", 15), ("B.Sc", 15), ("BCA", 15),
    ("Graduate", 15), ("M.Com", 16), ("MBA", 16), ("Post-graduate", 16), (9, 9), ("unknown thing", None),
    (None, None), ("", None),
])
def test_education(raw, ordinal):
    assert normalize_education(raw)[1] == ordinal


@pytest.mark.parametrize("raw,expected", [
    ("Studying", "active"), ("Ongoing", "active"), ("Active", "active"), ("Passed Out", "completed"),
    ("Completed", "completed"), ("Retained 12M", "completed"), ("Dropout", "dropped_out"), ("Dropped", "dropped_out"),
    ("Left", "dropped_out"), ("On hold", "on_hold"), ("???", None), (None, None),
])
def test_status(raw, expected):
    assert normalize_status(raw) == expected


@pytest.mark.parametrize("raw,expected", [("Y", True), ("yes", True), (True, True), ("N", False), ("no", False),
                                          ("maybe", None), (None, None)])
def test_bool(raw, expected):
    assert normalize_bool(raw) is expected


# ---------------------------------------------------------------- places
@pytest.mark.parametrize("raw,expected", [
    ("Mysuru", "Mysuru"), ("Mysore", "Mysuru"), ("Mysore Dist", "Mysuru"), ("Bengaluru", "Bengaluru Urban"),
    ("Bangalore", "Bengaluru Urban"), ("Bangalore Urban", "Bengaluru Urban"), ("Tumkur", "Tumakuru"),
    ("Tumakuru", "Tumakuru"), ("Belgaum", "Belagavi"), ("Chikballapur", "Chikkaballapura"),
    ("Mandya District", "Mandya"), ("Kolar Taluk", "Kolar"), ("Mysuruu", "Mysuru"), (None, None), ("", None),
])
def test_district(raw, expected):
    assert normalize_district(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("Karnataka", "Karnataka"), ("KA", "Karnataka"), ("karnatak", "Karnataka"),
    ("Maharashtra", "Maharashtra"), ("mh", "Maharashtra"), ("Tamilnadu", "Tamil Nadu"),
    ("Orissa", "Odisha"), ("New Delhi", "Delhi"), ("Pondicherry", "Puducherry"),
    (None, None), ("", None),
])
def test_state(raw, expected):
    assert normalize_state(raw) == expected


def test_extract_state_from_address():
    assert extract_state_from_address("#12, Hosahalli, Mandya Dist, Karnataka") == "Karnataka"
    assert extract_state_from_address("Pune, MH, India") == "Maharashtra"
    assert extract_state_from_address("#12, Hosahalli, Mandya Dist") is None
    assert extract_state_from_address(None) is None


def test_infer_state_for_district():
    assert infer_state_for_district("Mandya") == "Karnataka"
    assert infer_state_for_district("Bengaluru North") == "Karnataka"
    assert infer_state_for_district("Mysore") == "Karnataka"
    assert infer_state_for_district("Hyderabad") == "Telangana"
    assert infer_state_for_district("Vizag") == "Andhra Pradesh"
    assert infer_state_for_district("Trichy") == "Tamil Nadu"
    assert infer_state_for_district("Pune") == "Maharashtra"
    assert infer_state_for_district("Kochi") == "Kerala"
    assert infer_state_for_district("Unknownville") is None
    assert infer_state_for_district(None) is None


def test_village():
    a = normalize_village("Hosakote Village")
    b = normalize_village("Hoskote")
    assert a["clean"] == "hosakote"
    assert same_village(a, normalize_village("HOSAKOTE")) == "equal"
    assert same_village(a, b) in ("equal", "fuzzy")
    assert same_village(a, normalize_village("Maddur")) is None
    assert same_village(a, None) is None
    assert normalize_village("") is None


def test_parse_address():
    v, d = parse_address("#12, 2nd Cross, Hosahalli, Mandya Dist")
    assert d == "Mandya" and v["clean"] == "hosahalli"
    v, d = parse_address("#297, Near Bus Stand, Srinivaspur, Kolar")
    assert d == "Kolar" and v["clean"] == "srinivaspur"
    v, d = parse_address("Temple Street, Bengaluru")
    assert d == "Bengaluru Urban" and v is None
    assert parse_address(None) == (None, None)


# ---------------------------------------------------------------- aadhaar
def test_aadhaar_hash_only():
    out, w = normalize_aadhaar("0012 3456 7890")
    assert out["last4"] == "7890" and len(out["hash"]) == 64 and "001234567890" not in str(out)
    assert out["hash"] == hash_aadhaar("001234567890")
    assert normalize_aadhaar(1234567890.0)[1] == ["aadhaar_invalid"]
    assert normalize_aadhaar("1234")[1] == ["aadhaar_invalid"]
    assert normalize_aadhaar(None) == (None, [])
    assert normalize_aadhaar(float("nan")) == (None, [])


def test_masks():
    assert mask_phone("9845012345") == "98xxxxx345"
    assert mask_email("ravi.k@example.com") == "ra***@example.com"
    assert mask_phone(None) is None


# ---------------------------------------------------------------- whole records
def test_normalize_school_record():
    out = normalize_record({
        "portal_record_id": "sch-123456", "full_name": "Kum. Kavya  R", "gender": "F", "dob": "05/03/2008",
        "education": "X", "school_name": "GHS Maddur", "guardian_name": "S/o Ramappa", "village": "Maddur",
        "district": "Mandya Dist", "guardian_phone": 9845012345, "attendance_pct": "88.5", "annual_grade": "A",
        "start_date": "16/06/2021", "status": "Passed Out", "exit_date": "2024-03-28", "project_name": "2023-24",
    }, "SA")
    n = out["normalized"]
    assert out["errors"] == []
    assert n["portal_record_id"] == "SCH-123456"
    assert n["name"]["clean"] == "kavya r" and n["guardian"]["clean"] == "ramappa"
    assert n["dob"] == "2008-03-05" and n["dob_precision"] == "exact"
    assert n["phones"] == [{"value": "9845012345", "role": "guardian"}]
    assert n["district"] == "Mandya" and n["village"]["clean"] == "maddur"
    assert n["education"]["ordinal"] == 10
    assert n["enrollment"]["status"] == "completed" and n["enrollment"]["exit_date"] == "2024-03-28"
    assert n["enrollment"]["program_data"]["attendance_pct"] == 88.5


def test_normalize_record_with_state():
    out = normalize_record({
        "portal_record_id": "SKL10001", "full_name": "Asha Devi", "address": "12 MG Road, Mysuru, KA",
    }, "SD")
    assert out["normalized"]["district"] == "Mysuru"
    assert out["normalized"]["state"] == "Karnataka"
    out2 = normalize_record({
        "portal_record_id": "SCH-100001", "full_name": "Ravi Kumar", "district": "Mandya", "state": "karnataka",
    }, "SA")
    assert out2["normalized"]["state"] == "Karnataka"


def test_normalize_hiring_age_only_and_aadhaar_never_stored():
    out = normalize_record({
        "portal_record_id": "IH-2024-1234", "full_name": "Ravi Kumar", "age": 22, "gender": "Male",
        "phone": "+91 98450 12345", "alt_phone": "9845012345", "email": "RAVI@EXAMPLE.COM", "city": "Mysore",
        "start_date": "2024-01-10", "status": "Active", "employer": "Bosch", "aadhaar": "001234567890",
    }, "IH")
    n = out["normalized"]
    assert n["dob_precision"] == "age_only" and n["age"] == 22 and n["birth_year"] == 2001
    assert len(n["phones"]) == 1 and n["phones"][0]["role"] == "self"
    assert n["email"] == "ravi@example.com" and n["district"] == "Mysuru"
    assert "001234567890" not in str(out)
    assert n["aadhaar"]["last4"] == "7890"


def test_normalize_errors_and_warnings():
    out = normalize_record({"portal_record_id": "SKL00001", "full_name": "TEST", "phone": "9999999999",
                            "dob": "nonsense", "status": "weird"}, "SD")
    assert "junk_or_test_name" in out["errors"]
    assert "phone:phone_fake" in out["warnings"]
    assert "dob_unparseable" in out["warnings"] and "status_unrecognized" in out["warnings"]
    out = normalize_record({"full_name": None}, "SD")
    assert set(out["errors"]) == {"missing_name", "missing_portal_record_id"}
