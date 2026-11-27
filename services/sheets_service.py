"""
Google Sheets integration.

Responsible ONLY for appending processed OCR result rows to the
configured spreadsheet/worksheet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from googleapiclient.errors import HttpError

from config.google_auth import get_sheets_client
from config.settings import settings
from services.logger_service import get_logger, log_event
from utils.retry_utils import with_retry

logger = get_logger(__name__)

_HEADER_ROW = [
    "File Name",
    "Drive Link",
    "Raw OCR",
    "Clean OCR",
    "Confidence",
    "Status",
    "Upload Time",
    "Processing Time",
]


@dataclass(frozen=True)
class SheetRow:
    """Value object representing one row to append to the results sheet."""

    file_name: str
    drive_link: str
    raw_text: str
    clean_text: str
    confidence: float
    status: str
    upload_time: datetime
    processing_time_seconds: float

    def as_list(self) -> list[str]:
        return [
            self.file_name,
            self.drive_link,
            self.raw_text,
            self.clean_text,
            f"{self.confidence:.2f}",
            self.status,
            self.upload_time.isoformat(),
            f"{self.processing_time_seconds:.2f}",
        ]


class SheetsService:
    """Encapsulates all interactions with the Google Sheets API."""

    def __init__(self) -> None:
        self._client = get_sheets_client()
        self._spreadsheet_id = settings.google_sheets_spreadsheet_id
        self._sheet_name = settings.google_sheets_worksheet_name
        self._ensure_header_row()

    @with_retry(exceptions=(HttpError, ConnectionError, TimeoutError))
    def _ensure_header_row(self) -> None:
        """Write the header row if the worksheet currently looks empty."""
        result = (
            self._client.spreadsheets()
            .values()
            .get(spreadsheetId=self._spreadsheet_id, range=f"{self._sheet_name}!A1:H1")
            .execute()
        )
        if not result.get("values"):
            self._client.spreadsheets().values().update(
                spreadsheetId=self._spreadsheet_id,
                range=f"{self._sheet_name}!A1:H1",
                valueInputOption="RAW",
                body={"values": [_HEADER_ROW]},
            ).execute()
            log_event(logger, "SHEET_HEADER_INITIALIZED", sheet=self._sheet_name)

    @with_retry(exceptions=(HttpError, ConnectionError, TimeoutError))
    def append_row(self, row: SheetRow) -> None:
        """Append a single OCR result row to the configured worksheet."""
        self._client.spreadsheets().values().append(
            spreadsheetId=self._spreadsheet_id,
            range=f"{self._sheet_name}!A1",
            valueInputOption="USER_ENTERED",
            insertDataOption="INSERT_ROWS",
            body={"values": [row.as_list()]},
        ).execute()
        log_event(logger, "GOOGLE_SHEET_UPDATED", file_name=row.file_name, status=row.status)
