"""
Centralized, structured logging configuration.

Every module obtains its logger via `get_logger(__name__)` rather than
configuring logging independently. Logs are written both to the console
and to a rotating file under the configured log directory, in a
structured (key=value) format that is easy to grep or ingest later.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from config.settings import settings

_LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_configured = False


def _configure_root_logging() -> None:
    """Idempotently configure the root logger with console + file handlers."""
    global _configured
    if _configured:
        return

    root_logger = logging.getLogger("ocr_pipeline")
    root_logger.setLevel(settings.log_level)
    root_logger.propagate = False

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    file_handler = RotatingFileHandler(
        settings.log_dir / "pipeline.log",
        maxBytes=5 * 1024 * 1024,  # 5 MB
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    _configured = True


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger under the shared `ocr_pipeline` hierarchy."""
    _configure_root_logging()
    # Nest under the shared root so handlers/level apply uniformly.
    qualified_name = f"ocr_pipeline.{name}" if not name.startswith("ocr_pipeline") else name
    return logging.getLogger(qualified_name)


def log_event(logger: logging.Logger, event: str, **context: object) -> None:
    """
    Log a structured event line, e.g.:
        log_event(logger, "OCR_STARTED", file_id="abc123", file_name="doc.png")
        -> "OCR_STARTED | file_id=abc123 file_name=doc.png"
    """
    context_str = " ".join(f"{key}={value}" for key, value in context.items())
    logger.info("%s | %s", event, context_str)
