"""Repository ingestion package."""

from analyzer.ingestion.scanner import RepositoryScanError, scan_repository

__all__ = ["scan_repository", "RepositoryScanError"]
