"""
Centralized Google API authentication.

Provides a single source of truth for building authenticated clients for
Google Drive and Google Sheets, both backed by the same service-account
credentials. Centralizing this avoids duplicated auth logic scattered
across services (DRY + Single Responsibility).

Note: OCR no longer goes through Google Cloud (it uses local Tesseract
OCR via pytesseract - see services/ocr_service.py), so no Vision client
is defined here.
"""

from __future__ import annotations

from functools import lru_cache

from google.oauth2 import service_account
from googleapiclient.discovery import build, Resource

from config.settings import settings

# Scopes required across Drive + Sheets.
_SCOPES = [
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
]


@lru_cache(maxsize=1)
def get_credentials() -> service_account.Credentials:
    """Load and cache service-account credentials from the configured file."""
    return service_account.Credentials.from_service_account_file(
        settings.google_service_account_file, scopes=_SCOPES
    )


@lru_cache(maxsize=1)
def get_drive_client() -> Resource:
    """Return a cached, authenticated Google Drive API client."""
    return build("drive", "v3", credentials=get_credentials(), cache_discovery=False)


@lru_cache(maxsize=1)
def get_sheets_client() -> Resource:
    """Return a cached, authenticated Google Sheets API client."""
    return build(
        "sheets", "v4", credentials=get_credentials(), cache_discovery=False
    )
