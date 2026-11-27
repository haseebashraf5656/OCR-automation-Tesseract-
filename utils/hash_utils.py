"""SHA-256 hashing utilities used for duplicate detection."""

from __future__ import annotations

import hashlib
from pathlib import Path

_CHUNK_SIZE = 65536  # 64 KB - balances memory usage and I/O calls.


def compute_sha256(file_path: str | Path) -> str:
    """
    Compute the SHA-256 hash of a file's contents on disk.

    Reading in fixed-size chunks keeps memory usage constant regardless
    of file size, which matters for large scanned PDFs.
    """
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK_SIZE), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def compute_sha256_from_bytes(data: bytes) -> str:
    """Compute the SHA-256 hash of an in-memory byte string."""
    return hashlib.sha256(data).hexdigest()
