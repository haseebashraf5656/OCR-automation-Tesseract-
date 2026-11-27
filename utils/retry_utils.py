"""
Retry helpers built on top of `tenacity`.

Provides a single, centrally-configured retry decorator so every
service that calls an external API (Drive, Vision, Sheets) gets
consistent exponential-backoff behaviour rather than reimplementing
retry loops independently.
"""

from __future__ import annotations

import logging
from typing import Callable, TypeVar

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    before_sleep_log,
)

from config.settings import settings

logger = logging.getLogger("ocr_pipeline.retry")

T = TypeVar("T")


def with_retry(
    exceptions: tuple[type[Exception], ...] = (Exception,),
    attempts: int | None = None,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """
    Build a tenacity retry decorator with exponential backoff.

    Args:
        exceptions: Exception types that should trigger a retry.
        attempts: Overrides settings.max_retry_attempts if provided.
    """
    max_attempts = attempts or settings.max_retry_attempts
    return retry(
        reraise=True,
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=1, min=1, max=30),
        retry=retry_if_exception_type(exceptions),
        before_sleep=before_sleep_log(logger, logging.WARNING),
    )
