"""
ORM model for the `ocr_records` table plus the processing-status lifecycle
enum and the `duplicate_logs` audit table.
"""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.database import Base


class ProcessingStatus(str, enum.Enum):
    """Full lifecycle of a document as it moves through the pipeline."""

    PENDING = "Pending"
    PROCESSING = "Processing"
    COMPLETED = "Completed"
    DUPLICATE = "Duplicate"
    RETRYING = "Retrying"
    FAILED = "Failed"
    NEEDS_REVIEW = "Needs Review"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OCRRecord(Base):
    """One row per unique document (by SHA-256 hash) processed by the pipeline."""

    __tablename__ = "ocr_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    file_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    file_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    file_name: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)

    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)

    upload_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    drive_link: Mapped[str] = mapped_column(String(1024), nullable=False)

    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    clean_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    processing_status: Mapped[str] = mapped_column(
        Enum(ProcessingStatus, native_enum=False, length=32),
        default=ProcessingStatus.PENDING,
        nullable=False,
        index=True,
    )
    processing_duration: Mapped[float | None] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper only
        return (
            f"<OCRRecord id={self.id} file_name={self.file_name!r} "
            f"status={self.processing_status}>"
        )


class DuplicateLog(Base):
    """Audit trail of every duplicate upload detected via SHA-256 comparison."""

    __tablename__ = "duplicate_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_id: Mapped[str] = mapped_column(String(128), nullable=False)
    file_name: Mapped[str] = mapped_column(String(512), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    original_record_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("ocr_records.id"), nullable=True
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<DuplicateLog file_name={self.file_name!r} hash={self.file_hash[:8]}...>"
