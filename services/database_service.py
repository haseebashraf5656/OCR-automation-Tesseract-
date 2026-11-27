"""
Database service.

The ONLY module allowed to perform direct SQLAlchemy CRUD operations
against `ocr_records`, `error_logs`, and `duplicate_logs`. All other
services/workflow code goes through this class, keeping persistence
concerns isolated (Single Responsibility + easy to mock in tests).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from models.database import session_scope
from models.error_log import ErrorLog
from models.ocr_record import DuplicateLog, OCRRecord, ProcessingStatus
from services.logger_service import get_logger, log_event

logger = get_logger(__name__)


class DatabaseService:
    """Encapsulates all SQLite persistence for the OCR pipeline."""

    # ---------------------------------------------------------------
    # OCRRecord operations
    # ---------------------------------------------------------------

    def get_record_by_hash(self, file_hash: str) -> OCRRecord | None:
        with session_scope() as session:
            stmt = select(OCRRecord).where(OCRRecord.file_hash == file_hash)
            record = session.execute(stmt).scalar_one_or_none()
            if record is not None:
                session.expunge(record)
            return record

    def get_record_by_file_id(self, file_id: str) -> OCRRecord | None:
        with session_scope() as session:
            stmt = select(OCRRecord).where(OCRRecord.file_id == file_id)
            record = session.execute(stmt).scalar_one_or_none()
            if record is not None:
                session.expunge(record)
            return record

    def create_pending_record(
        self,
        *,
        file_id: str,
        file_hash: str,
        file_name: str,
        mime_type: str,
        file_size: int,
        width: int | None,
        height: int | None,
        upload_time: datetime,
        drive_link: str,
    ) -> OCRRecord:
        """Create the initial record for a newly-detected file, status=Pending."""
        with session_scope() as session:
            record = OCRRecord(
                file_id=file_id,
                file_hash=file_hash,
                file_name=file_name,
                mime_type=mime_type,
                file_size=file_size,
                width=width,
                height=height,
                upload_time=upload_time,
                drive_link=drive_link,
                processing_status=ProcessingStatus.PENDING,
            )
            session.add(record)
            session.flush()
            session.refresh(record)
            session.expunge(record)
            log_event(logger, "DATABASE_RECORD_CREATED", file_id=file_id, status="Pending")
            return record

    def update_status(self, file_id: str, status: ProcessingStatus) -> None:
        with session_scope() as session:
            stmt = select(OCRRecord).where(OCRRecord.file_id == file_id)
            record = session.execute(stmt).scalar_one_or_none()
            if record is None:
                return
            record.processing_status = status
            log_event(logger, "DATABASE_UPDATED", file_id=file_id, status=status.value)

    def complete_record(
        self,
        *,
        file_id: str,
        raw_text: str,
        clean_text: str,
        confidence: float,
        processing_duration: float,
        status: ProcessingStatus,
    ) -> None:
        """Persist final OCR results and mark the record as Completed/Needs Review."""
        with session_scope() as session:
            stmt = select(OCRRecord).where(OCRRecord.file_id == file_id)
            record = session.execute(stmt).scalar_one_or_none()
            if record is None:
                return
            record.raw_text = raw_text
            record.clean_text = clean_text
            record.confidence = confidence
            record.processing_duration = processing_duration
            record.processing_status = status
            log_event(
                logger,
                "DATABASE_RECORD_COMPLETED",
                file_id=file_id,
                status=status.value,
                confidence=round(confidence, 2),
            )

    # ---------------------------------------------------------------
    # DuplicateLog operations
    # ---------------------------------------------------------------

    def log_duplicate(
        self, *, file_id: str, file_name: str, file_hash: str, original_record_id: int | None
    ) -> None:
        with session_scope() as session:
            session.add(
                DuplicateLog(
                    file_id=file_id,
                    file_name=file_name,
                    file_hash=file_hash,
                    original_record_id=original_record_id,
                )
            )

    # ---------------------------------------------------------------
    # ErrorLog operations
    # ---------------------------------------------------------------

    def log_error(
        self, *, file_id: str, error_message: str, retry_attempt: int, resolved: bool = False
    ) -> None:
        with session_scope() as session:
            session.add(
                ErrorLog(
                    file_id=file_id,
                    error_message=error_message[:4000],  # guard against unbounded growth
                    retry_attempt=retry_attempt,
                    resolved=resolved,
                )
            )
        log_event(
            logger,
            "ERROR_LOGGED",
            file_id=file_id,
            retry_attempt=retry_attempt,
        )

    def mark_errors_resolved(self, file_id: str) -> None:
        """Mark all prior error log entries for a file as resolved once it succeeds."""
        with session_scope() as session:
            stmt = select(ErrorLog).where(
                ErrorLog.file_id == file_id, ErrorLog.resolved.is_(False)
            )
            for error in session.execute(stmt).scalars():
                error.resolved = True
