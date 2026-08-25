"""
Repository scanner.

Entry point: :func:`scan_repository`.

Pipeline
--------
Local directory path
    → recursive file walk (excluded dirs pruned)
    → binary / unreadable filter
    → language detection
    → metadata extraction (size, lines, SHA-256)
    → :class:`~analyzer.models.ingestion.RepositoryManifest`
"""

import hashlib
import logging
from pathlib import Path
from typing import FrozenSet, Optional

from analyzer.ingestion.filters import (
    DEFAULT_IGNORED_DIRS,
    is_binary_file,
    is_excluded_dir,
)
from analyzer.ingestion.metadata import compute_file_size, compute_line_count, compute_sha256
from analyzer.language_detection.detector import detect_language
from analyzer.models.ingestion import FileMetadata, RepositoryManifest

logger = logging.getLogger(__name__)


class RepositoryScanError(Exception):
    """Raised when the repository path is invalid or unreadable."""


def _make_repository_id(root: Path) -> str:
    """Derive a stable ID from the absolute repository path."""
    return hashlib.sha256(str(root).encode()).hexdigest()


def scan_repository(
    repo_path: str | Path,
    ignored_dirs: Optional[FrozenSet[str]] = None,
) -> RepositoryManifest:
    """Scan a local repository and return a :class:`RepositoryManifest`.

    Parameters
    ----------
    repo_path:
        Absolute or relative path to the repository root directory.
    ignored_dirs:
        Set of directory basenames to skip during the walk.
        Defaults to :data:`~analyzer.ingestion.filters.DEFAULT_IGNORED_DIRS`.

    Returns
    -------
    RepositoryManifest
        Populated manifest with metadata for every qualifying source file.

    Raises
    ------
    RepositoryScanError
        When *repo_path* does not exist, is a file, or cannot be accessed due
        to a permission error.
    """
    if ignored_dirs is None:
        ignored_dirs = DEFAULT_IGNORED_DIRS

    root = Path(repo_path).resolve()

    # ------------------------------------------------------------------
    # Path validation
    # ------------------------------------------------------------------
    if not root.exists():
        raise RepositoryScanError(f"Repository path does not exist: {root}")
    if root.is_file():
        raise RepositoryScanError(
            f"Repository path points to a file, not a directory: {root}"
        )
    if not root.is_dir():
        raise RepositoryScanError(f"Repository path is not a directory: {root}")

    supported: list[FileMetadata] = []
    ignored: list[str] = []
    total_files = 0

    # ------------------------------------------------------------------
    # Recursive walk — prune excluded directories in-place
    # ------------------------------------------------------------------
    for current_dir, subdirs, filenames in root.walk() if hasattr(root, "walk") else _os_walk(root):
        # Prune excluded sub-directories so os.walk won't descend into them.
        subdirs[:] = [
            d for d in subdirs if not is_excluded_dir(d, ignored_dirs)
        ]

        for filename in filenames:
            file_path = current_dir / filename
            total_files += 1
            rel = str(file_path.relative_to(root))

            # Skip binary / unreadable files
            if is_binary_file(file_path):
                logger.debug("Skipping binary file: %s", rel)
                ignored.append(rel)
                continue

            # Attempt metadata extraction
            try:
                size = compute_file_size(file_path)
                lines = compute_line_count(file_path)
                sha = compute_sha256(file_path)
            except PermissionError as exc:
                logger.warning("Permission denied reading %s: %s", rel, exc)
                ignored.append(rel)
                continue
            except OSError as exc:
                logger.warning("Could not read %s: %s", rel, exc)
                ignored.append(rel)
                continue

            language = detect_language(file_path)

            supported.append(
                FileMetadata(
                    relative_path=rel,
                    absolute_path=str(file_path),
                    filename=file_path.name,
                    extension=file_path.suffix.lstrip(".").lower(),
                    language=language,
                    file_size=size,
                    line_count=lines,
                    sha256=sha,
                )
            )

    return RepositoryManifest(
        repository_id=_make_repository_id(root),
        repository_name=root.name,
        repository_root=str(root),
        total_files=total_files,
        supported_files=supported,
        ignored_files=ignored,
    )


# ---------------------------------------------------------------------------
# Compatibility shim for Python < 3.12 (Path.walk added in 3.12)
# ---------------------------------------------------------------------------

import os


def _os_walk(root: Path):
    """Yield (Path, [str], [str]) tuples — mirrors Path.walk for older Python."""
    for dirpath, dirnames, filenames in os.walk(root):
        yield Path(dirpath), dirnames, filenames
