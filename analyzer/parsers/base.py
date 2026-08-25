"""
Base parser interface.

Every language-specific parser must return a :class:`ParseResult` so that
the extraction layer can work with a uniform contract regardless of language.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from tree_sitter import Node, Tree


@dataclass
class ParseResult:
    """Outcome of parsing a single source file."""

    language: str
    """Language label used to produce this result."""

    source: bytes
    """Original source bytes (kept for text extraction from nodes)."""

    tree: Optional[Tree] = None
    """Tree-sitter parse tree. ``None`` when parsing was not attempted."""

    root_node: Optional[Node] = None
    """Convenience reference to ``tree.root_node``."""

    has_errors: bool = False
    """``True`` when the parse tree contains ERROR nodes."""

    error_message: Optional[str] = None
    """Human-readable description when parsing failed outright."""

    @classmethod
    def error(cls, language: str, source: bytes, message: str) -> "ParseResult":
        """Construct a failed result without a tree."""
        return cls(language=language, source=source, error_message=message)
