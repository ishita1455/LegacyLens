"""
Search / retrieval endpoints.

GET /search/entities?q=<query>          — case-insensitive name substring search
GET /search/name/{name}                 — exact name lookup (returns all matches)
GET /search/semantic?q=<query>&limit=10 — natural-language semantic search (hybrid)
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from analyzer.retrieval.graph_retriever import GraphRetriever
from analyzer.retrieval.hybrid_retriever import HybridRetriever
from backend.dependencies import get_graph_retriever, get_hybrid_retriever
from backend.schemas.graph import EntityListResponse, EntityResponse
from backend.schemas.retrieval import SearchResultListResponse
from backend.schemas.semantic import SemanticSearchListResponse

router = APIRouter(prefix="/search", tags=["Search"])


@router.get(
    "/entities",
    response_model=SearchResultListResponse,
    summary="Search entities by name",
    description=(
        "Case-insensitive substring search over all Class, Function, and Method names. "
        "For example, ``?q=calc`` matches ``calculate``, ``Calculator``, etc."
    ),
)
def search_entities(
    q: str = Query(..., min_length=1, description="Search string (minimum 1 character)."),
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> SearchResultListResponse:
    results = retriever.search_code_entities(q)
    return SearchResultListResponse.from_graph_entities(query=q, entities=results)


@router.get(
    "/name/{name}",
    response_model=EntityListResponse,
    summary="Find entities by exact name",
    description=(
        "Return all Class, Function, and Method nodes whose ``name`` property "
        "exactly matches ``name`` (case-sensitive)."
    ),
)
def find_by_name(
    name: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> EntityListResponse:
    results = retriever.find_entities_by_name(name)
    return EntityListResponse.from_graph_entities(results)


@router.get(
    "/semantic",
    response_model=SemanticSearchListResponse,
    summary="Semantic hybrid search",
    description=(
        "Natural-language search over indexed code using vector embeddings + "
        "Neo4j graph context. "
        "Example: ``?q=function+that+calculates+tax``.\n\n"
        "Requires ``EMBEDDING_API_KEY`` and ``QDRANT_URL`` to be configured. "
        "Returns 503 when either service is unavailable."
    ),
)
def semantic_search(
    q: str = Query(
        ...,
        min_length=1,
        description="Natural-language search query.",
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Maximum number of results (1–50).",
    ),
    repository_id: str = Query(
        default=None,
        description="Optional: restrict results to a specific repository ID.",
    ),
    depth: int = Query(
        default=1,
        ge=1,
        le=5,
        description="Graph context depth for enrichment (1–5).",
    ),
    hybrid: HybridRetriever = Depends(get_hybrid_retriever),
) -> SemanticSearchListResponse:
    try:
        results = hybrid.search(
            query=q,
            limit=limit,
            repository_id=repository_id,
            graph_depth=depth,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Semantic search failed: {exc}",
        ) from exc
    return SemanticSearchListResponse.from_hybrid_results(query=q, results=results)
