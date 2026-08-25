"""AST extraction — language-specific traversal producing the Code Intelligence Model."""

from analyzer.extraction.java_extractor import extract_java
from analyzer.extraction.python_extractor import extract_python

__all__ = ["extract_python", "extract_java"]
