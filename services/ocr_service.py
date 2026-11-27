"""
Tesseract OCR integration (via pytesseract + Pillow).

Responsible ONLY for turning an image/PDF file on disk into raw OCR
text plus a confidence score. Cleaning, persistence, and business
rules live elsewhere.

This module replaces the previous Google Cloud Vision implementation.
It exposes the exact same public interface (`OCRResult`, and
`OCRService.extract_text(file_path) -> OCRResult`) so no other module
in the pipeline (workflow/pipeline.py, etc.) needed to change.

CONFIDENCE LIMITATION:
Tesseract reports confidence per recognized word on a native 0-100
scale (unlike Vision's 0-1 scale), so no rescaling is needed. However,
Tesseract's confidence estimates are generally coarser and less
reliable than Google Vision's, especially on noisy or low-resolution
scans. Treat the confidence score as an approximate quality signal,
not a calibrated probability.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytesseract
from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError
from pytesseract import Output, TesseractError, TesseractNotFoundError

from config.settings import settings
from services.logger_service import get_logger, log_event
from utils.retry_utils import with_retry

logger = get_logger(__name__)

# Formats Pillow can open directly. PDFs are intentionally excluded here -
# rasterizing a PDF to an image is a separate concern outside this service's
# responsibility (see README "Future improvements" for adding PDF support).
_PIL_OPENABLE_SUFFIXES = {".jpg", ".jpeg", ".png"}


@dataclass(frozen=True)
class OCRResult:
    """Value object for a completed OCR pass. Interface unchanged from the
    previous Vision-based implementation, so downstream code (pipeline,
    database, sheets) requires no modification."""

    raw_text: str
    confidence: float  # 0-100 scale


class OCRService:
    """Encapsulates all interactions with the local Tesseract OCR engine."""

    def __init__(self) -> None:
        self._configure_tesseract_binary()

    # ---------------------------------------------------------------
    # Setup / validation
    # ---------------------------------------------------------------

    @staticmethod
    def _configure_tesseract_binary() -> None:
        """
        Point pytesseract at the configured Tesseract executable (if any)
        and fail fast, with a clear error, if Tesseract is not installed
        or the configured path is invalid. Doing this once at service
        construction avoids wasting retry attempts on a permanent
        configuration error later, inside extract_text().
        """
        if settings.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

        try:
            version = pytesseract.get_tesseract_version()
            log_event(logger, "TESSERACT_ENGINE_READY", version=str(version))
        except TesseractNotFoundError as exc:
            raise RuntimeError(
                "Tesseract OCR executable was not found. Either install "
                "Tesseract and ensure it is on your system PATH, or set "
                "TESSERACT_CMD in your .env file to the full path of the "
                "tesseract executable (e.g. "
                r"C:\Program Files\Tesseract-OCR\tesseract.exe on Windows). "
                "See README.md for OS-specific installation instructions."
            ) from exc

    # ---------------------------------------------------------------
    # Public OCR entry point
    # ---------------------------------------------------------------

    @with_retry(exceptions=(TesseractError, OSError, RuntimeError))
    def extract_text(self, file_path: str | Path) -> OCRResult:
        """
        Run OCR on a local image file and return the raw extracted text
        plus an aggregate confidence score (0-100).
        """
        path = Path(file_path)

        if path.suffix.lower() not in _PIL_OPENABLE_SUFFIXES:
            raise RuntimeError(
                f"Unsupported image format for local OCR: '{path.suffix}'. "
                f"Supported formats: {sorted(_PIL_OPENABLE_SUFFIXES)}."
            )

        try:
            with Image.open(path) as image:
                preprocessed = self._preprocess_image(image)
                raw_text = pytesseract.image_to_string(preprocessed)
                confidence = self._compute_average_confidence(preprocessed)
        except UnidentifiedImageError as exc:
            raise RuntimeError(f"Unable to open or decode image: {path.name}") from exc
        except TesseractNotFoundError as exc:
            # Defensive: covers the rare case where the binary becomes
            # unavailable after startup (e.g. path removed mid-run).
            raise RuntimeError(
                "Tesseract executable became unavailable during OCR. "
                "Verify TESSERACT_CMD / your system PATH."
            ) from exc

        log_event(
            logger,
            "OCR_TEXT_EXTRACTED",
            file_name=path.name,
            characters=len(raw_text),
            confidence=round(confidence, 2),
        )
        return OCRResult(raw_text=raw_text, confidence=confidence)

    # ---------------------------------------------------------------
    # Preprocessing (bonus requirement)
    # ---------------------------------------------------------------

    @staticmethod
    def _preprocess_image(image: Image.Image) -> Image.Image:
        """
        Lightweight preprocessing pipeline to improve OCR accuracy on
        typical scanned/photographed documents, using only Pillow:
            1. Convert to grayscale.
            2. Increase contrast.
            3. Apply binarization (thresholding) to a clean black/white image.
        Kept entirely inside this service so no other module is affected.
        """
        grayscale = ImageOps.grayscale(image)
        contrasted = ImageEnhance.Contrast(grayscale).enhance(2.0)
        threshold = 150
        binarized = contrasted.point(lambda pixel: 255 if pixel > threshold else 0)
        return binarized

    # ---------------------------------------------------------------
    # Confidence estimation
    # ---------------------------------------------------------------

    @staticmethod
    def _compute_average_confidence(image: Image.Image) -> float:
        """
        Compute a document-level confidence score (0-100) by averaging
        the per-word confidence values reported by Tesseract. Tesseract
        reports -1 for entries with no recognizable text (e.g. spacing/
        layout artifacts), which are excluded from the average. Falls
        back to 0.0 if no confident words are found (e.g. blank image).

        NOTE: This is an approximation. Tesseract's confidence model is
        less consistent than Google Vision's, particularly on skewed,
        low-resolution, or handwritten text. See module docstring.
        """
        data = pytesseract.image_to_data(image, output_type=Output.DICT)
        confidences = [
            float(conf) for conf in data.get("conf", []) if conf not in ("-1", -1) and float(conf) >= 0
        ]

        if not confidences:
            return 0.0

        return sum(confidences) / len(confidences)
