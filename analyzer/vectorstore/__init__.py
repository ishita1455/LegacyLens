"""
Qdrant vector-store wrapper.

Isolates all Qdrant-specific code from the rest of the application so it
can be swapped or mocked without touching business logic.

Public API
----------
QdrantStore       — collection management, upsert, search, delete
VectorSearchResult — one result from a semantic search
QdrantConfig      — configuration dataclass read from env vars
QdrantError       — raised on connection or operation failures
"""

from analyzer.vectorstore.qdrant_store import (
    QdrantConfig,
    QdrantError,
    QdrantStore,
    VectorSearchResult,
)

__all__ = ["QdrantStore", "VectorSearchResult", "QdrantConfig", "QdrantError"]
