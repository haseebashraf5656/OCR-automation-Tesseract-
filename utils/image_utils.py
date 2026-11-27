"""Image inspection utilities built on Pillow."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError


@dataclass(frozen=True)
class ImageDimensions:
    """Simple value object for width/height, in pixels."""

    width: int | None
    height: int | None


def get_image_dimensions(file_path: str | Path) -> ImageDimensions:
    """
    Return the (width, height) of an image file in pixels.

    Returns (None, None) for non-raster formats such as PDF, where
    Pillow cannot open the file directly without a rasterization step
    that is out of scope for metadata extraction.
    """
    path = Path(file_path)
    if path.suffix.lower() == ".pdf":
        return ImageDimensions(width=None, height=None)

    try:
        with Image.open(path) as img:
            return ImageDimensions(width=img.width, height=img.height)
    except (UnidentifiedImageError, OSError):
        return ImageDimensions(width=None, height=None)


def get_file_size_bytes(file_path: str | Path) -> int:
    """Return the size of a file on disk, in bytes."""
    return Path(file_path).stat().st_size
