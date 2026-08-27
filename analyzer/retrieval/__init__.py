"""
Graph Retrieval Layer for LegacyLens.

Provides read-only access to the Neo4j knowledge graph built in Step 5,
returning structured context objects ready for downstream RAG/LLM use.

Public API
----------
GraphRetriever   — all query methods against the Neo4j graph
GraphEntity      — lightweight result dataclass for a single node
GraphRelationship — lightweight result dataclass for an edge
CodeContext      — structured context bundle for an entity
HybridRetriever  — combines graph context with Qdrant semantic search
HybridSearchResult — one result from a hybrid search
"""

from analyzer.retrieval.graph_retriever import (
    CodeContext,
    GraphEntity,
    GraphRelationship,
    GraphRetriever,
)
from analyzer.retrieval.hybrid_retriever import HybridRetriever, HybridSearchResult

__all__ = [
    "GraphRetriever",
    "GraphEntity",
    "GraphRelationship",
    "CodeContext",
    "HybridRetriever",
    "HybridSearchResult",
]
