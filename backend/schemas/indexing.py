"""Pydantic schemas for repository indexing responses."""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class IndexStatistics(BaseModel):
    """Statistics returned by the indexing pipeline, serialised as JSON."""

    repository_id: str
    files_discovered: int = 0
    files_processed: int = 0
    files_failed: int = 0
    chunks_created: int = 0
    chunks_indexed: int = 0
    embedding_batches: int = 0
    graph_nodes_created: int = 0
    graph_relationships_created: int = 0
    status: str = "completed"
    errors: List[str] = []

    @classmethod
    def from_indexing_stats(cls, stats) -> "IndexStatistics":
        """Build from an :class:`~analyzer.pipeline.indexing_pipeline.IndexingStats` object."""
        return cls(
            repository_id=stats.repository_id,
            files_discovered=stats.files_discovered,
            files_processed=stats.files_processed,
            files_failed=stats.files_failed,
            chunks_created=stats.chunks_created,
            chunks_indexed=stats.chunks_indexed,
            embedding_batches=stats.embedding_batches,
            graph_nodes_created=stats.graph_nodes_created,
            graph_relationships_created=stats.graph_relationships_created,
            status=stats.status,
            errors=stats.errors,
        )


class IndexRequest(BaseModel):
    """Request body for POST /repositories/{id}/index."""

    repository_path: str = Field(
        ...,
        description="Absolute path to the repository root directory.",
    )


class IndexResponse(BaseModel):
    """Response returned by POST /repositories/{id}/index."""

    message: str
    statistics: IndexStatistics


class IndexStatusResponse(BaseModel):
    """Response returned by GET /repositories/{id}/index/status."""

    repository_id: str
    last_indexed_at: Optional[str] = None
    last_result: Optional[IndexStatistics] = None
    message: str
