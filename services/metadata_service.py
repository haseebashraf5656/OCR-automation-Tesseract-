"""
Metadata extraction service.

Combines Drive-provided metadata with locally-derived image metadata
(resolution, size) into a single structured object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from services.drive_service import DriveFile
from utils.image_utils import get_file_size_bytes, get_image_dimensions


@dataclass(frozen=True)
class FileMetadata:
    """Complete metadata for a single processed document."""

    file_id: str
    file_name: str
    extension: str
    mime_type: str
    file_size_bytes: int
    width: int | None
    height: int | None
    upload_time: datetime
    drive_link: str


class MetadataService:
    """Extracts and assembles structured metadata for a downloaded file."""

    @staticmethod
    def extract(drive_file: DriveFile, local_path: Path, drive_link: str) -> FileMetadata:
        dimensions = get_image_dimensions(local_path)
        actual_size = get_file_size_bytes(local_path)

        return FileMetadata(
            file_id=drive_file.file_id,
            file_name=drive_file.name,
            extension=local_path.suffix.lstrip("."),
            mime_type=drive_file.mime_type,
            file_size_bytes=actual_size,
            width=dimensions.width,
            height=dimensions.height,
            upload_time=drive_file.created_time,
            drive_link=drive_link,
        )
