"""
Hybrid retriever.

Combines graph-based context (from :class:`GraphRetriever`) with
semantic vector search (from :class:`QdrantStore`) to produce rich,
natural-language-query-friendly results.

Architecture
------------
::

    Natural-language query
          ↓
    EmbeddingClient.embed(query)
          ↓
    QdrantStore.search(vector)   ←── vector neighbours
          ↓
    [for each hit] GraphRetriever.get_code_context(entity_id)
          ↓
    HybridSearchResult (merged graph + semantic metadata)

The graph step is optional: if no graph context is found for a hit (the
Neo4j graph may not yet contain the entity) the result is still returned
with only the Qdrant metadata.

Failure modes
-------------
* When Qdrant is unavailable, :meth:`search` raises
  :class:`~analyzer.vectorstore.qdrant_store.QdrantError` — never silently
  returns fabricated results.
* When graph enrichment fails for an individual result, the hit is still
  returned without graph context (degraded-gracefully mode).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from analyzer.retrieval.graph_retriever import CodeContext, GraphEntity, GraphRetriever
from analyzer.vectorstore.qdrant_store import QdrantStore, VectorSearchResult

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------


@dataclass
class HybridSearchResult:
    """A single result from :meth:`HybridRetriever.search`.

    Attributes
    ----------
    entity_id:
        Stable Neo4j entity ID.
    entity_name:
        Human-readable name of the matched entity.
    file_path:
        Source file that defines the entity.
    entity_type:
        ``"function"``, ``"method"``, ``"class"``, or ``"file"``.
    language:
        ``"python"`` or ``"java"``.
    score:
        Cosine similarity score from Qdrant (0–1).
    context:
        Full :class:`~analyzer.retrieval.graph_retriever.CodeContext`
        bundle when graph enrichment succeeded; ``None`` otherwise.
    vector_payload:
        Raw Qdrant payload (chunk metadata).
    """

    entity_id: str
    entity_name: Optional[str]
    file_path: Optional[str]
    entity_type: Optional[str]
    language: Optional[str]
    score: float
    context: Optional[CodeContext] = None
    vector_payload: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_vector_result(
        cls,
        hit: VectorSearchResult,
        context: Optional[CodeContext] = None,
    ) -> "HybridSearchResult":
        return cls(
            entity_id=hit.entity_id,
            entity_name=hit.entity_name,
            file_path=hit.file_path,
            entity_type=hit.entity_type,
            language=hit.language,
            score=hit.score,
            context=context,
            vector_payload=hit.payload,
        )


# ---------------------------------------------------------------------------
# HybridRetriever
# ---------------------------------------------------------------------------


class HybridRetriever:
    """Merge Qdrant semantic search with Neo4j graph context.

    Parameters
    ----------
    graph_retriever:
        A connected :class:`~analyzer.retrieval.graph_retriever.GraphRetriever`.
    qdrant_store:
        An initialised :class:`~analyzer.vectorstore.qdrant_store.QdrantStore`.
    embedding_client:
        An :class:`~analyzer.embeddings.client.EmbeddingClient` that can embed
        the query string.
    enrich_with_graph:
        When ``True`` (default), each Qdrant hit is enriched with graph
        context.  Set to ``False`` when graph is unavailable or speed
        is more important than context depth.
    """

    def __init__(
        self,
        graph_retriever: GraphRetriever,
        qdrant_store: QdrantStore,
        embedding_client: Any,  # EmbeddingClient — typed loosely for testability
        enrich_with_graph: bool = True,
    ) -> None:
        self._graph = graph_retriever
        self._qdrant = qdrant_store
        self._embedder = embedding_client
        self._enrich = enrich_with_graph

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def search(
        self,
        query: str,
        limit: int = 10,
        repository_id: Optional[str] = None,
        graph_depth: int = 1,
    ) -> List[HybridSearchResult]:
        """Perform a natural-language semantic search over indexed code.

        1. Embeds *query* with the configured embedding client.
        2. Performs a nearest-neighbour search in Qdrant.
        3. Optionally enriches each hit with graph context.

        Parameters
        ----------
        query:
            Natural-language description of what you're looking for,
            e.g. ``"function that calculates tax"``.
        limit:
            Maximum number of results to return (1–50).
        repository_id:
            When set, restrict results to a single repository.
        graph_depth:
            Depth passed to :meth:`~analyzer.retrieval.graph_retriever.GraphRetriever.get_code_context`
            for graph enrichment.

        Returns
        -------
        List[HybridSearchResult]
            Ordered by descending similarity score.  Never empty when
            the index contains relevant content.

        Raises
        ------
        analyzer.embeddings.client.EmbeddingError
            When the embedding API call fails.
        analyzer.vectorstore.qdrant_store.QdrantError
            When Qdrant is unavailable.
        """
        limit = max(1, min(limit, 50))

        # 1. Embed the query
        query_vector = self._embedder.embed(query)

        # 2. Vector search
        hits = self._qdrant.search(
            query_vector=query_vector,
            limit=limit,
            repository_id=repository_id,
        )
        logger.debug("Qdrant returned %d hits for query=%r", len(hits), query[:60])

        # 3. Optionally enrich with graph context
        results: List[HybridSearchResult] = []
        for hit in hits:
            context: Optional[CodeContext] = None
            if self._enrich and hit.entity_id:
                try:
                    ctx = self._graph.get_code_context(
                        hit.entity_id, max_depth=graph_depth
                    )
                    if ctx.entity is not None:
                        context = ctx
                except Exception as exc:
                    logger.warning(
                        "Graph enrichment failed for entity '%s': %s",
                        hit.entity_id,
                        exc,
                    )
            results.append(
                HybridSearchResult.from_vector_result(hit, context=context)
            )

        return results

    def search_without_graph(
        self,
        query: str,
        limit: int = 10,
        repository_id: Optional[str] = None,
    ) -> List[HybridSearchResult]:
        """Fast path: semantic search without graph enrichment.

        Useful when the graph is unavailable or the caller only needs
        the Qdrant metadata (entity name, file path, score).
        """
        limit = max(1, min(limit, 50))
        query_vector = self._embedder.embed(query)
        hits = self._qdrant.search(
            query_vector=query_vector,
            limit=limit,
            repository_id=repository_id,
        )
        return [HybridSearchResult.from_vector_result(h) for h in hits]
