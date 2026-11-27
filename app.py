"""
OCR Automation Pipeline - Application Entrypoint.

Usage:
    python app.py            # continuously poll Google Drive (production mode)
    python app.py --once     # run a single scan/process cycle and exit (useful for cron / testing)
"""

from __future__ import annotations

import argparse
import sys

from models.database import init_db
from services.logger_service import get_logger, log_event
from workflow.pipeline import OCRPipeline

logger = get_logger("app")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OCR Automation Pipeline")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single scan-and-process cycle instead of polling forever.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    log_event(logger, "APP_BOOTSTRAP_STARTED")
    init_db()
    log_event(logger, "DATABASE_INITIALIZED")

    pipeline = OCRPipeline()

    try:
        if args.once:
            pipeline.run_once()
            log_event(logger, "APP_SINGLE_RUN_COMPLETE")
        else:
            pipeline.run_forever()
    except KeyboardInterrupt:
        log_event(logger, "APP_SHUTDOWN_REQUESTED")
        return 0
    except Exception:  # noqa: BLE001 - final safety net at process boundary
        logger.exception("Fatal error - pipeline terminated unexpectedly.")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
