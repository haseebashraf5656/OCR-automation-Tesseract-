"""
Google Drive integration.

Responsible ONLY for:
    - Listing/watching a Drive folder for new supported files.
    - Downloading file contents to local disk.
    - Generating shareable links.

No OCR, database, or business logic lives here (Single Responsibility).
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload

from config.google_auth import get_drive_client
from config.settings import settings
from services.logger_service import get_logger, log_event
from utils.retry_utils import with_retry

logger = get_logger(__name__)

_SUPPORTED_MIME_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "application/pdf": "pdf",
}

_DRIVE_QUERY_TEMPLATE = (
    "'{folder_id}' in parents and trashed = false and "
    "(mimeType = 'image/jpeg' or mimeType = 'image/png' or mimeType = 'application/pdf')"
)


@dataclass(frozen=True)
class DriveFile:
    """Value object describing a file discovered in the watched Drive folder."""

    file_id: str
    name: str
    mime_type: str
    size_bytes: int
    created_time: datetime
    web_view_link: str


class DriveService:
    """Encapsulates all interactions with the Google Drive API."""

    def __init__(self) -> None:
        self._client = get_drive_client()

    @with_retry(exceptions=(HttpError, ConnectionError, TimeoutError))
    def list_new_files(self) -> list[DriveFile]:
        """
        List all supported files currently in the watched Drive folder.

        The caller (pipeline) is responsible for filtering out files that
        have already been processed, via hash-based duplicate detection.
        Listing (rather than relying on Drive push notifications) keeps
        the implementation simple, dependency-free, and resilient to
        missed webhook deliveries.
        """
        query = _DRIVE_QUERY_TEMPLATE.format(folder_id=settings.google_drive_folder_id)
        files: list[DriveFile] = []
        page_token: str | None = None

        while True:
            response = (
                self._client.files()
                .list(
                    q=query,
                    spaces="drive",
                    fields=(
                        "nextPageToken, files(id, name, mimeType, size, "
                        "createdTime, webViewLink)"
                    ),
                    pageToken=page_token,
                    pageSize=100,
                )
                .execute()
            )

            for item in response.get("files", []):
                files.append(
                    DriveFile(
                        file_id=item["id"],
                        name=item["name"],
                        mime_type=item["mimeType"],
                        size_bytes=int(item.get("size", 0) or 0),
                        created_time=datetime.fromisoformat(
                            item["createdTime"].replace("Z", "+00:00")
                        ),
                        web_view_link=item.get(
                            "webViewLink",
                            f"https://drive.google.com/file/d/{item['id']}/view",
                        ),
                    )
                )

            page_token = response.get("nextPageToken")
            if not page_token:
                break

        log_event(logger, "DRIVE_SCAN_COMPLETE", files_found=len(files))
        return files

    @with_retry(exceptions=(HttpError, ConnectionError, TimeoutError))
    def download_file(self, drive_file: DriveFile) -> Path:
        """Download a Drive file's bytes to the local download directory."""
        extension = _SUPPORTED_MIME_TYPES.get(drive_file.mime_type, "bin")
        local_path = settings.download_dir / f"{drive_file.file_id}.{extension}"

        request = self._client.files().get_media(fileId=drive_file.file_id)
        buffer = io.BytesIO()
        downloader = MediaIoBaseDownload(buffer, request)

        done = False
        while not done:
            _, done = downloader.next_chunk()

        local_path.write_bytes(buffer.getvalue())
        log_event(
            logger,
            "FILE_DOWNLOADED",
            file_id=drive_file.file_id,
            local_path=str(local_path),
        )
        return local_path

    def get_shareable_link(self, drive_file: DriveFile) -> str:
        """Return (or construct) a shareable Drive link for the file."""
        return drive_file.web_view_link or (
            f"https://drive.google.com/file/d/{drive_file.file_id}/view"
        )

    @staticmethod
    def is_supported_mime_type(mime_type: str) -> bool:
        return mime_type in _SUPPORTED_MIME_TYPES
