"""
Duplicate-detection service.

Duplicate detection is ALWAYS based on SHA-256 content hash, never on
filename, per the project requirements. This module is intentionally
tiny and dependency-light so its correctness is easy to verify.
"""

from __future__ import annotations

from dataclasses import dataclass

from models.ocr_record import OCRRecord
from services.database_service import DatabaseService
from services.logger_service import get_logger, log_event

logger = get_logger(__name__)


@dataclass(frozen=True)
class DuplicateCheckResult:
    is_duplicate: bool
    original_record: OCRRecord | None = None


class DuplicateService:
    """Checks and records duplicate uploads using the file's content hash."""

    def __init__(self, database_service: DatabaseService) -> None:
        self._db = database_service

    def check(self, file_hash: str) -> DuplicateCheckResult:
        """Check the database for an existing record with the same hash."""
        existing = self._db.get_record_by_hash(file_hash)
        if existing is not None:
            log_event(
                logger,
                "DUPLICATE_DETECTED",
                file_hash=file_hash[:12] + "...",
                original_file_name=existing.file_name,
            )
            return DuplicateCheckResult(is_duplicate=True, original_record=existing)
        return DuplicateCheckResult(is_duplicate=False)

    def record_duplicate(self, file_id: str, file_name: str, file_hash: str, original_record: OCRRecord) -> None:
        """Persist a duplicate-detection event to the duplicate_logs table."""
        self._db.log_duplicate(
            file_id=file_id,
            file_name=file_name,
            file_hash=file_hash,
            original_record_id=original_record.id,
        )
        log_event(logger, "DUPLICATE_LOGGED", file_id=file_id, file_name=file_name)
