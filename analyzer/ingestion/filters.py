"""
File and directory filtering for the repository scanner.

``DEFAULT_IGNORED_DIRS`` is the canonical list of directories that are skipped
during scanning.  Pass a custom set to :func:`is_excluded_dir` or the scanner
to override it.
"""

from pathlib import Path
from typing import FrozenSet

# ---------------------------------------------------------------------------
# Configurable defaults
# ---------------------------------------------------------------------------

DEFAULT_IGNORED_DIRS: FrozenSet[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        "target",
        ".idea",
        ".vscode",
    }
)

# Heuristic: if this many bytes at the start of a file contain a null byte,
# we treat the file as binary.
_BINARY_CHECK_BYTES = 8_192


def is_excluded_dir(name: str, ignored_dirs: FrozenSet[str] = DEFAULT_IGNORED_DIRS) -> bool:
    """Return ``True`` when a directory basename should be skipped entirely.

    Parameters
    ----------
    name:
        Basename of the directory (not a full path).
    ignored_dirs:
        Set of directory names to treat as excluded.
        Defaults to :data:`DEFAULT_IGNORED_DIRS`.
    """
    return name in ignored_dirs


def is_binary_file(path: Path) -> bool:
    """Return ``True`` when *path* appears to be a binary file.

    The check reads the first :data:`_BINARY_CHECK_BYTES` bytes and looks for
    a null byte, which is a reliable indicator of non-text content.

    Parameters
    ----------
    path:
        Path to an existing file.
    """
    try:
        with path.open("rb") as fh:
            chunk = fh.read(_BINARY_CHECK_BYTES)
        return b"\x00" in chunk
    except OSError:
        # If we can't read it, treat it as binary/unreadable.
        return True
