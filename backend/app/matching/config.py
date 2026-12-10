from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path

import yaml
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import AppSetting


@lru_cache
def _file_config(path: str) -> dict:
    return yaml.safe_load(Path(path).read_text())


def load_config(db: Session | None = None) -> dict:
    """Config file merged with runtime overrides (Settings -> Matching)."""
    cfg = copy.deepcopy(_file_config(get_settings().matching_config_path))
    if db is not None:
        row = db.get(AppSetting, "matching")
        if row and row.value:
            for section in ("thresholds", "weights", "guards"):
                cfg[section].update(row.value.get(section, {}))
    return cfg


def save_overrides(db: Session, overrides: dict) -> dict:
    row = db.get(AppSetting, "matching")
    if row is None:
        row = AppSetting(key="matching", value={})
        db.add(row)
    value = dict(row.value or {})
    for section in ("thresholds", "weights", "guards"):
        if section in overrides:
            value[section] = {**value.get(section, {}), **overrides[section]}
    row.value = value
    db.flush()  # Session.get() does not see pending rows
    return load_config(db)
