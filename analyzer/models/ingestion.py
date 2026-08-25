"""
Data models for the repository ingestion pipeline.

These models are designed to be serialisable and passed downstream
to Tree-sitter parsing and static-analysis stages.
"""

from dataclasses import dataclass, field
from typing import List


@dataclass
class FileMetadata:
    """Metadata for a single source file discovered during repository scanning."""

    relative_path: str
    """Path relative to the repository root (used for portability)."""

    absolute_path: str
    """Absolute filesystem path (used for reading during later pipeline stages)."""

    filename: str
    """Bare filename including extension, e.g. ``main.py``."""

    extension: str
    """Lowercase file extension without the leading dot, e.g. ``py``.
    Empty string when the file has no extension."""

    language: str
    """Detected language label: ``python``, ``java``, or ``other``."""

    file_size: int
    """File size in bytes."""

    line_count: int
    """Number of lines in the file (newline-separated)."""

    sha256: str
    """Hex-encoded SHA-256 digest of the file contents."""


@dataclass
class RepositoryManifest:
    """Summary manifest produced after scanning a repository."""

    repository_id: str
    """Unique identifier for this scan (SHA-256 of the repository root path)."""

    repository_name: str
    """Inferred repository name (the root directory's basename)."""

    repository_root: str
    """Absolute path to the repository root directory."""

    total_files: int
    """Total number of files discovered before filtering."""

    supported_files: List[FileMetadata] = field(default_factory=list)
    """FileMetadata objects for all files that passed filtering."""

    ignored_files: List[str] = field(default_factory=list)
    """Relative paths of files that were skipped (binary, unreadable, excluded dir)."""
