"""Application settings, all overridable through environment variables (see .env.example)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_DIR / ".env"), ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = f"sqlite:///{BACKEND_DIR / 'nirmaan.db'}"
    secret_key: str = "dev-secret-change-me-0123456789abcdef"
    jwt_expiry_minutes: int = 60 * 12
    aadhaar_salt: str = "dev-aadhaar-salt-change-me"

    admin_email: str = "admin@nirmaan.local"
    admin_password: str = "admin123"
    pm_email: str = "pm@nirmaan.local"
    pm_password: str = "pm123"
    field_email: str = "field@nirmaan.local"
    field_password: str = "field123"

    # Portal API keys, used for seeding hashed keys. Format "SCHOOL:key1,SKILLS:key2,HIRING:key3"
    portal_api_keys: str = "SCHOOL:dev-school-key,SKILLS:dev-skills-key,HIRING:dev-hiring-key"

    upload_dir: str = str(BACKEND_DIR / "storage")
    max_upload_mb: int = 20

    ocr_engine: str = "tesseract"  # tesseract | mock
    ocr_ground_truth_path: str = str(REPO_DIR / "datagen" / "out" / "scans" / "ocr_ground_truth.json")
    ocr_confidence_threshold: float = 70.0

    matching_config_path: str = str(Path(__file__).resolve().parent / "matching_config.yaml")

    # Notifications
    dry_run: bool = True
    dedupe_window_days: int = 14
    send_rate_per_second: float = 20.0
    sms_provider: str = ""  # empty -> console
    whatsapp_provider: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@nirmaan.local"
    apply_link: str = "https://nirmaan.example.org/apply"
    contact_phone: str = "080-0000-0000"

    as_of_date: str = ""  # YYYY-MM-DD; empty = today

    run_worker: bool = True
    nightly_hour: int = 2
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Built frontend (frontend/dist) to serve from the API, for single-container deployments. Empty = API only.
    static_dir: str = ""


def as_of():
    """Reference date for ages / eligibility."""
    from datetime import date

    s = get_settings().as_of_date
    return date.fromisoformat(s) if s else date.today()


@lru_cache
def get_settings() -> Settings:
    return Settings()
