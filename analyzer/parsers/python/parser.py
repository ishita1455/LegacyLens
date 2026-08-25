"""
Tree-sitter Python parser.

Responsibilities
----------------
- Load the Python grammar once (module-level singleton).
- Expose :func:`parse_python` which accepts raw source bytes and returns a
  :class:`~analyzer.parsers.base.ParseResult`.
- Does *not* perform AST traversal or entity extraction.
"""

from __future__ import annotations

import logging

from tree_sitter import Language, Parser

import tree_sitter_python as _tspy

from analyzer.parsers.base import ParseResult

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level singletons — constructed once to avoid repeated overhead.
# ---------------------------------------------------------------------------

_LANGUAGE = Language(_tspy.language())
_PARSER = Parser(_LANGUAGE)

LANGUAGE_LABEL = "python"


def parse_python(source: bytes) -> ParseResult:
    """Parse *source* bytes as Python and return a :class:`ParseResult`.

    Parameters
    ----------
    source:
        Raw UTF-8 (or compatible) source bytes.

    Returns
    -------
    ParseResult
        Always returns a result; ``has_errors`` is set when the tree contains
        ERROR nodes.  An empty source file produces a valid tree with an
        empty ``module`` root node.
    """
    if not isinstance(source, (bytes, bytearray)):
        return ParseResult.error(LANGUAGE_LABEL, b"", "source must be bytes")

    try:
        tree = _PARSER.parse(source)
    except Exception as exc:  # pragma: no cover — tree-sitter rarely raises
        logger.warning("Tree-sitter failed to parse Python source: %s", exc)
        return ParseResult.error(LANGUAGE_LABEL, source, str(exc))

    has_errors = _tree_has_errors(tree.root_node)
    return ParseResult(
        language=LANGUAGE_LABEL,
        source=source,
        tree=tree,
        root_node=tree.root_node,
        has_errors=has_errors,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _tree_has_errors(node) -> bool:
    """Return ``True`` if *node* or any descendant is an ERROR / MISSING node."""
    if node.type in ("ERROR", "MISSING"):
        return True
    return any(_tree_has_errors(child) for child in node.children)
