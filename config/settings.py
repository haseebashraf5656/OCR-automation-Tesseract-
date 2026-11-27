"""
Centralized application configuration.

All configuration is loaded once from environment variables (via a .env
file) and exposed through a single immutable `Settings` dataclass instance
named `settings`. No other module should call `os.getenv` directly -
this keeps configuration access consistent, testable, and centralized
(Single Responsibility + Dependency Inversion).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Load the .env file once, as early as possible.
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


def _get_env(name: str, default: str | None = None, required: bool = False) -> str:
    """Fetch an environment variable with optional required-ness checking."""
    value = os.getenv(name, default)
    if required and not value:
        raise EnvironmentError(
            f"Missing required environment variable: '{name}'. "
            f"Did you copy .env.example to .env and fill it in?"
        )
    return value


@dataclass(frozen=True)
class Settings:
    """Immutable, centralized configuration object for the whole pipeline."""

    # Google Drive
    google_drive_folder_id: str
    google_service_account_file: str

    # Google Sheets
    google_sheets_spreadsheet_id: str
    google_sheets_worksheet_name: str

    # OCR Engine (Tesseract)
    # Optional: full path to the tesseract executable. Leave unset/empty if
    # `tesseract` is already available on the system PATH (typical on
    # Linux/macOS after a package-manager install).
    tesseract_cmd: str | None

    # Application behaviour
    poll_interval_seconds: int
    max_retry_attempts: int
    min_confidence_threshold: float
    download_dir: Path

    # Database
    database_url: str

    # Logging
    log_level: str
    log_dir: Path

    # Supported file types
    supported_mime_extensions: tuple = field(
        default=("jpg", "jpeg", "png", "pdf"), repr=False
    )

    def ensure_directories(self) -> None:
        """Create runtime directories that must exist before the app starts."""
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        (BASE_DIR / "database").mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    """Build a Settings instance from the current environment."""
    settings_obj = Settings(
        google_drive_folder_id=_get_env("GOOGLE_DRIVE_FOLDER_ID", required=True),
        google_service_account_file=_get_env(
            "GOOGLE_SERVICE_ACCOUNT_FILE",
            default="config/service_account.json",
            required=True,
        ),
        google_sheets_spreadsheet_id=_get_env(
            "GOOGLE_SHEETS_SPREADSHEET_ID", required=True
        ),
        google_sheets_worksheet_name=_get_env(
            "GOOGLE_SHEETS_WORKSHEET_NAME", default="OCR_Results"
        ),
        tesseract_cmd=(_get_env("TESSERACT_CMD", default="") or None),
        poll_interval_seconds=int(_get_env("POLL_INTERVAL_SECONDS", default="30")),
        max_retry_attempts=int(_get_env("MAX_RETRY_ATTEMPTS", default="3")),
        min_confidence_threshold=float(
            _get_env("MIN_CONFIDENCE_THRESHOLD", default="70")
        ),
        download_dir=BASE_DIR / _get_env("DOWNLOAD_DIR", default="downloads"),
        database_url=_get_env("DATABASE_URL", default="sqlite:///database/ocr.db"),
        log_level=_get_env("LOG_LEVEL", default="INFO"),
        log_dir=BASE_DIR / _get_env("LOG_DIR", default="logs"),
    )
    settings_obj.ensure_directories()
    return settings_obj


# Singleton settings instance used throughout the application.
settings = load_settings()
