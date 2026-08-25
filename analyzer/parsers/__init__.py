"""Parser package — language-specific Tree-sitter wrappers."""

from analyzer.parsers.base import ParseResult
from analyzer.parsers.java.parser import parse_java
from analyzer.parsers.python.parser import parse_python

__all__ = ["ParseResult", "parse_python", "parse_java"]
