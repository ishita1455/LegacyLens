"""
JavaScript/TypeScript parser using tree-sitter.
"""
from __future__ import annotations

import tree_sitter_javascript as ts_js
import tree_sitter_typescript as ts_ts
from tree_sitter import Language, Parser

from analyzer.parsers.base import ParseResult

# Build language objects
JS_LANGUAGE = Language(ts_js.language())
TS_LANGUAGE = Language(ts_ts.language_typescript())

def parse_javascript(source: bytes, language: str = "javascript") -> ParseResult:
    """Parse JavaScript or TypeScript source code.

    Parameters
    ----------
    source:
        Source code as bytes.
    language:
        Either "javascript" or "typescript".

    Returns
    -------
    ParseResult
        Contains the tree-sitter tree and language name.
    """
    parser = Parser()
    
    if language == "typescript":
        parser.set_language(TS_LANGUAGE)
    else:
        parser.set_language(JS_LANGUAGE)
    
    tree = parser.parse(source)
    
    return ParseResult(
        tree=tree,
        language=language,
        source=source,
    )


def parse_typescript(source: bytes) -> ParseResult:
    """Parse TypeScript source code.

    Parameters
    ----------
    source:
        TypeScript source code as bytes.

    Returns
    -------
    ParseResult
        Contains the tree-sitter tree and language name.
    """
    return parse_javascript(source, language="typescript")
