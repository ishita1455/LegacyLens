"""
Progress event schemas for SSE streaming during indexing.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional


Stage = Literal[
    "scanning", "parsing", "embedding", "graph_building", "complete", "error"
]

STAGE_PERCENT: Dict[Stage, int] = {
    "scanning":      20,
    "parsing":       45,
    "embedding":     75,
    "graph_building": 95,
    "complete":      100,
    "error":         0,
}


@dataclass
class LanguageBreakdown:
    """Per-language file counts from the scan stage."""
    python: int = 0
    java: int = 0
    other: int = 0
    total: int = 0

    @property
    def supported(self) -> int:
        return self.python + self.java

    @property
    def supported_ratio(self) -> float:
        return self.supported / self.total if self.total > 0 else 0.0


@dataclass
class SkippedFile:
    path: str
    reason: str


@dataclass
class ProgressEvent:
    """A single SSE event payload."""
    stage: Stage
    percent: int
    message: str

    language_breakdown: Optional[LanguageBreakdown] = None
    files_parsed: int = 0
    files_failed: int = 0
    chunks_created: int = 0
    chunks_indexed: int = 0
    graph_nodes: int = 0
    graph_edges: int = 0
    skipped_files: List[SkippedFile] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    is_warning: bool = False
    warning_message: str = ""