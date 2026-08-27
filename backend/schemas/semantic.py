"""Pydantic schemas for semantic/hybrid search responses."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from backend.schemas.graph import CodeContextResponse


class SemanticSearchResultResponse(BaseModel):
    """A single hybrid search result combining vector score + graph context."""

    entity_id: str = Field(..., description="Stable Neo4j entity ID.")
    entity_name: Optional[str] = Field(None, description="Entity name.")
    file_path: Optional[str] = Field(None, description="Source file path.")
    entity_type: Optional[str] = Field(
        None, description="'function', 'method', 'class', or 'file'."
    )
    language: Optional[str] = Field(None, description="'python' or 'java'.")
    score: float = Field(..., description="Cosine similarity score (0–1).")
    context: Optional[CodeContextResponse] = Field(
        None, description="Graph context bundle (callers, callees, parents, etc.)."
    )

    @classmethod
    def from_hybrid_result(cls, result: Any) -> "SemanticSearchResultResponse":
        """Build from a :class:`~analyzer.retrieval.hybrid_retriever.HybridSearchResult`."""
        ctx_resp = None
        if result.context is not None:
            ctx_resp = CodeContextResponse.from_code_context(result.context)
        return cls(
            entity_id=result.entity_id,
            entity_name=result.entity_name,
            file_path=result.file_path,
            entity_type=result.entity_type,
            language=result.language,
            score=result.score,
            context=ctx_resp,
        )


class SemanticSearchListResponse(BaseModel):
    """Response body for ``GET /search/semantic``."""

    query: str = Field(..., description="The natural-language query string.")
    items: List[SemanticSearchResultResponse]
    count: int

    @classmethod
    def from_hybrid_results(
        cls, query: str, results: List[Any]
    ) -> "SemanticSearchListResponse":
        items = [SemanticSearchResultResponse.from_hybrid_result(r) for r in results]
        return cls(query=query, items=items, count=len(items))
