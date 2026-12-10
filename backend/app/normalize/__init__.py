"""Normalization library (plan section 7)."""
from .contact import mask_email, mask_phone, normalize_aadhaar, normalize_email, normalize_phone  # noqa: F401
from .dates import age_on, parse_date, parse_dob  # noqa: F401
from .misc import normalize_bool, normalize_education, normalize_gender, normalize_status  # noqa: F401
from .names import canon_token, clean_name, is_junk_name, name_features, name_key  # noqa: F401
from .places import (  # noqa: F401
    extract_state_from_address,
    infer_state_for_district,
    normalize_district,
    normalize_state,
    normalize_village,
    parse_address,
    same_village,
)
from .record import normalize_record  # noqa: F401
