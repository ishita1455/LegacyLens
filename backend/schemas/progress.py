"""
Progress event schemas for the indexing pipeline SSE stream.

These are plain dataclasses (not Pydantic) — they are used internally
by the progress service and serialized via ``dataclasses.asdict()``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional


# ── stage literal ────────────────────────────────────────────────────────────
Stage = Literal[
    "scanning", "parsing", "embedding", "graph_building", "complete", "error"
]

STAGE_PERCENT: Dict[str, int] = {
    "scanning":       20,
    "parsing":        45,
    "embedding":      75,
    "graph_building": 95,
    "complete":       100,
    "error":          0,
}


# ── sub-models ───────────────────────────────────────────────────────────────
@dataclass
class LanguageBreakdown:
    """Per-language file counts produced during the scanning stage."""

    python: int = 0
    java: int = 0
    other: int = 0
    total: int = 0

    @property
    def supported(self) -> int:
        """Count of files whose language is supported (Python + Java)."""
        return self.python + self.java

    @property
    def supported_ratio(self) -> float:
        """Fraction of total files that are supported (0.0 when total == 0)."""
        return self.supported / self.total if self.total > 0 else 0.0


@dataclass
class SkippedFile:
    """A file that was excluded during the parsing stage."""

    path: str
    reason: str  # e.g. "unsupported_language" | "parse_error: <msg>" | "binary"


# ── main event model ─────────────────────────────────────────────────────────
@dataclass
class ProgressEvent:
    """
    A single SSE event payload emitted by ``run_indexing_with_progress``.

    Every event carries a ``stage`` and ``percent``; the remaining fields
    are populated progressively as the pipeline advances.
    """

    stage: Stage
    percent: int
    message: str

    # ── scanning-stage enrichment ────────────────────────────────────────────
    language_breakdown: Optional[LanguageBreakdown] = None

    # ── parsing-stage enrichment ─────────────────────────────────────────────
    files_parsed: int = 0
    files_failed: int = 0

    # ── embedding-stage enrichment ───────────────────────────────────────────
    chunks_created: int = 0
    chunks_indexed: int = 0

    # ── graph-building-stage enrichment ─────────────────────────────────────
    graph_nodes: int = 0
    graph_edges: int = 0

    # ── cross-stage collections ──────────────────────────────────────────────
    skipped_files: List[SkippedFile] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    # ── warning flag (low supported-file ratio) ──────────────────────────────
    is_warning: bool = False
    warning_message: str = ""
