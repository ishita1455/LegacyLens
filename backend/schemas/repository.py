"""Pydantic schemas for repository and file responses."""

from __future__ import annotations

from typing import Any, List, Optional

from pydantic import BaseModel, Field


class CreateRepositoryRequest(BaseModel):
    """Request body for creating a new repository."""

    repository_id: str = Field(..., description="Unique identifier for the repository")
    name: Optional[str] = Field(None, description="Human-readable repository name")
    description: Optional[str] = Field(None, description="Repository description")


class RepositoryResponse(BaseModel):
    """A repository node."""

    id: str
    name: Optional[str] = None

    @classmethod
    def from_graph_entity(cls, entity: Any) -> "RepositoryResponse":
        props = entity.properties if hasattr(entity, "properties") else {}
        return cls(id=entity.id, name=props.get("name"))


class FileResponse(BaseModel):
    """A single source file in the repository."""

    id: str
    file_path: Optional[str] = None
    language: Optional[str] = None

    @classmethod
    def from_graph_entity(cls, entity: Any) -> "FileResponse":
        props = entity.properties if hasattr(entity, "properties") else {}
        return cls(
            id=entity.id,
            file_path=props.get("file_path"),
            language=props.get("language"),
        )


class FileListResponse(BaseModel):
    """A list of files with a count."""

    items: List[FileResponse]
    count: int

    @classmethod
    def from_graph_entities(cls, entities: List[Any]) -> "FileListResponse":
        items = [FileResponse.from_graph_entity(e) for e in entities]
        return cls(items=items, count=len(items))


class RepositoryGraphSummary(BaseModel):
    """High-level graph statistics for a repository.

    Returned by ``GET /repositories/{repository_id}/graph``.
    """

    repository_id: str
    repository_name: Optional[str] = None
    total_files: int = Field(0, description="Number of source files.")
    files: List[FileResponse] = Field(default_factory=list)
