"""
File-level metadata extraction: size, line count, SHA-256.
"""

import hashlib
from pathlib import Path


# Chunk size used when streaming file content for hashing.
_HASH_CHUNK_BYTES = 65_536


def compute_file_size(path: Path) -> int:
    """Return the file size in bytes.

    Parameters
    ----------
    path:
        Path to an existing file.

    Returns
    -------
    int
        Size in bytes.
    """
    return path.stat().st_size


def compute_line_count(path: Path) -> int:
    """Return the number of lines in a text file.

    The file is read with ``errors='replace'`` so that non-UTF-8 bytes do not
    raise an exception.  A trailing newline does **not** add a phantom extra
    line.

    Parameters
    ----------
    path:
        Path to an existing text file.

    Returns
    -------
    int
        Number of lines (0 for an empty file).
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text:
        return 0
    lines = text.splitlines()
    return len(lines)


def compute_sha256(path: Path) -> str:
    """Return the hex-encoded SHA-256 digest of a file's raw bytes.

    The file is read in chunks to keep memory usage low for large files.

    Parameters
    ----------
    path:
        Path to an existing file.

    Returns
    -------
    str
        64-character lowercase hex string.
    """
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()
