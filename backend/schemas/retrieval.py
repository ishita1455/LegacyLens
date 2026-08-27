"""Pydantic schemas for search/retrieval responses."""

from __future__ import annotations

from typing import Any, List, Optional

from pydantic import BaseModel, Field

from backend.schemas.graph import EntityResponse


class SearchResultResponse(BaseModel):
    """A single search result."""

    id: str
    label: str
    name: Optional[str] = None
    file_path: Optional[str] = None
    start_line: Optional[int] = None
    end_line: Optional[int] = None

    @classmethod
    def from_graph_entity(cls, entity: Any) -> "SearchResultResponse":
        props = entity.properties if hasattr(entity, "properties") else {}
        return cls(
            id=entity.id,
            label=entity.label,
            name=props.get("name"),
            file_path=props.get("file_path"),
            start_line=props.get("start_line"),
            end_line=props.get("end_line"),
        )


class SearchResultListResponse(BaseModel):
    """Paginated search results."""

    query: str = Field(..., description="The search string that was used.")
    items: List[SearchResultResponse]
    count: int

    @classmethod
    def from_graph_entities(
        cls, query: str, entities: List[Any]
    ) -> "SearchResultListResponse":
        items = [SearchResultResponse.from_graph_entity(e) for e in entities]
        return cls(query=query, items=items, count=len(items))
