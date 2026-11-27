"""Text-cleaning utilities applied to raw OCR output."""

from __future__ import annotations

import re

_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_BLANK_LINE_RE = re.compile(r"\n\s*\n+")
_TRAILING_WHITESPACE_RE = re.compile(r"[ \t]+\n")


def clean_ocr_text(raw_text: str | None) -> str:
    """
    Normalize raw OCR text into a clean, storage-ready string.

    Steps performed:
        1. Strip trailing whitespace from each line.
        2. Collapse repeated spaces/tabs into a single space.
        3. Collapse blank/whitespace-only lines into a single blank line.
        4. Strip leading/trailing whitespace from the whole document.
    """
    if not raw_text:
        return ""

    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = _TRAILING_WHITESPACE_RE.sub("\n", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    text = _MULTI_BLANK_LINE_RE.sub("\n\n", text)
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)

    return text.strip()
