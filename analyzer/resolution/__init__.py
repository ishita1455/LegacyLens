"""
Cross-file symbol indexing and call resolution.

Public API
----------
SymbolIndex   — builds a searchable index of all entities across a repository
CallResolver  — resolves Call objects to concrete entity IDs using the index
"""

from analyzer.resolution.resolver import CallResolver
from analyzer.resolution.symbol_index import SymbolEntry, SymbolIndex

__all__ = ["SymbolIndex", "SymbolEntry", "CallResolver"]
