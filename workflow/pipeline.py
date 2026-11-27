"""
Pipeline orchestration.

`OCRPipeline` wires together all services and implements the exact
workflow described in the project spec:

    detect -> hash -> duplicate check -> download -> metadata ->
    OCR (with retry) -> clean -> persist -> sheets -> log

Each processing step is wrapped so that a failure on ONE document
never crashes the whole pipeline (functional requirement: "Never
allow the application to crash because of one failed document").
"""

from __future__ import annotations

import time
from pathlib import Path

from config.settings import settings
from models.ocr_record import ProcessingStatus
from services.database_service import DatabaseService
from services.drive_service import DriveFile, DriveService
from services.duplicate_service import DuplicateService
from services.logger_service import get_logger, log_event
from services.metadata_service import MetadataService
from services.ocr_service import OCRService
from services.sheets_service import SheetRow, SheetsService
from utils.hash_utils import compute_sha256
from utils.text_cleaner import clean_ocr_text

logger = get_logger(__name__)


class OCRPipeline:
    """Coordinates the full lifecycle of processing documents from Drive."""

    def __init__(self) -> None:
        self.drive_service = DriveService()
        self.ocr_service = OCRService()
        self.sheets_service = SheetsService()
        self.database_service = DatabaseService()
        self.duplicate_service = DuplicateService(self.database_service)
        self.metadata_service = MetadataService()

    # ---------------------------------------------------------------
    # Public entry points
    # ---------------------------------------------------------------

    def run_once(self) -> None:
        """Scan the watched Drive folder once and process any new files."""
        drive_files = self.drive_service.list_new_files()
        for drive_file in drive_files:
            if self.database_service.get_record_by_file_id(drive_file.file_id) is not None:
                # Already processed (or currently tracked) this exact Drive file id;
                # skip re-processing on this scan.
                continue

            self._process_file_safely(drive_file)

    def run_forever(self) -> None:
        """Continuously poll the Drive folder at the configured interval."""
        log_event(
            logger,
            "PIPELINE_STARTED",
            poll_interval_seconds=settings.poll_interval_seconds,
            folder_id=settings.google_drive_folder_id,
        )
        while True:
            try:
                self.run_once()
            except Exception as exc:  # noqa: BLE001 - top-level safety net
                logger.exception("Unhandled error during polling cycle: %s", exc)
            time.sleep(settings.poll_interval_seconds)

    # ---------------------------------------------------------------
    # Internal processing
    # ---------------------------------------------------------------

    def _process_file_safely(self, drive_file: DriveFile) -> None:
        """
        Process a single file end-to-end, guaranteeing that any exception
        is caught, logged, and reflected in the record's status rather
        than propagating and killing the whole pipeline.
        """
        log_event(logger, "NEW_FILE_DETECTED", file_id=drive_file.file_id, file_name=drive_file.name)
        start_time = time.monotonic()
        local_path: Path | None = None

        try:
            local_path = self.drive_service.download_file(drive_file)
            file_hash = compute_sha256(local_path)

            duplicate_result = self.duplicate_service.check(file_hash)
            if duplicate_result.is_duplicate:
                self._handle_duplicate(drive_file, file_hash, duplicate_result.original_record)
                return

            drive_link = self.drive_service.get_shareable_link(drive_file)
            metadata = self.metadata_service.extract(drive_file, local_path, drive_link)

            record = self.database_service.create_pending_record(
                file_id=metadata.file_id,
                file_hash=file_hash,
                file_name=metadata.file_name,
                mime_type=metadata.mime_type,
                file_size=metadata.file_size_bytes,
                width=metadata.width,
                height=metadata.height,
                upload_time=metadata.upload_time,
                drive_link=metadata.drive_link,
            )
            self.database_service.update_status(record.file_id, ProcessingStatus.PROCESSING)

            raw_text, confidence = self._run_ocr_with_retry(local_path, record.file_id)

            clean_text = clean_ocr_text(raw_text)
            duration = time.monotonic() - start_time

            status = (
                ProcessingStatus.NEEDS_REVIEW
                if confidence < settings.min_confidence_threshold
                else ProcessingStatus.COMPLETED
            )

            self.database_service.complete_record(
                file_id=record.file_id,
                raw_text=raw_text,
                clean_text=clean_text,
                confidence=confidence,
                processing_duration=duration,
                status=status,
            )
            self.database_service.mark_errors_resolved(record.file_id)

            self.sheets_service.append_row(
                SheetRow(
                    file_name=metadata.file_name,
                    drive_link=metadata.drive_link,
                    raw_text=raw_text,
                    clean_text=clean_text,
                    confidence=confidence,
                    status=status.value,
                    upload_time=metadata.upload_time,
                    processing_time_seconds=duration,
                )
            )

            log_event(
                logger,
                "PROCESSING_COMPLETE",
                file_id=record.file_id,
                status=status.value,
                duration_seconds=round(duration, 2),
            )

        except Exception as exc:  # noqa: BLE001 - isolate per-document failures
            self._handle_failure(drive_file, exc)
        finally:
            self._cleanup_local_file(local_path)

    def _run_ocr_with_retry(self, local_path: Path, file_id: str) -> tuple[str, float]:
        """
        Run OCR, logging each retry attempt to the ErrorLogs table and
        updating status to Retrying. `OCRService.extract_text` already
        performs exponential-backoff retries internally (tenacity); this
        wrapper adds pipeline-level visibility and status transitions.
        """
        log_event(logger, "OCR_STARTED", file_id=file_id)
        self.database_service.update_status(file_id, ProcessingStatus.PROCESSING)

        try:
            result = self.ocr_service.extract_text(local_path)
            log_event(logger, "OCR_COMPLETED", file_id=file_id)
            return result.raw_text, result.confidence
        except Exception as exc:
            self.database_service.update_status(file_id, ProcessingStatus.RETRYING)
            self.database_service.log_error(
                file_id=file_id, error_message=str(exc), retry_attempt=settings.max_retry_attempts
            )
            raise

    def _handle_duplicate(self, drive_file: DriveFile, file_hash: str, original_record) -> None:
        self.duplicate_service.record_duplicate(
            file_id=drive_file.file_id,
            file_name=drive_file.name,
            file_hash=file_hash,
            original_record=original_record,
        )
        log_event(
            logger,
            "DUPLICATE_SKIPPED",
            file_id=drive_file.file_id,
            file_name=drive_file.name,
            original_file_name=original_record.file_name if original_record else None,
        )

    def _handle_failure(self, drive_file: DriveFile, exc: Exception) -> None:
        logger.exception(
            "Failed to process file_id=%s file_name=%s: %s",
            drive_file.file_id,
            drive_file.name,
            exc,
        )
        self.database_service.log_error(
            file_id=drive_file.file_id,
            error_message=str(exc),
            retry_attempt=settings.max_retry_attempts,
        )
        # Only flip to Failed if a record already exists; otherwise the
        # failure occurred before persistence (e.g. download error) and
        # there is nothing to update.
        if self.database_service.get_record_by_file_id(drive_file.file_id) is not None:
            self.database_service.update_status(drive_file.file_id, ProcessingStatus.FAILED)
        log_event(logger, "PROCESSING_FAILED", file_id=drive_file.file_id, error=str(exc))

    @staticmethod
    def _cleanup_local_file(local_path: Path | None) -> None:
        """Remove the temporary downloaded file to avoid unbounded disk growth."""
        if local_path is not None and local_path.exists():
            try:
                local_path.unlink()
            except OSError:
                pass
