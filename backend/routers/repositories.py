"""
Repository endpoints.

GET /repositories/{repository_id}         — fetch repository node
GET /repositories/{repository_id}/files   — list files in repository
GET /repositories/{repository_id}/graph   — repository graph summary
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from analyzer.retrieval.graph_retriever import GraphRetriever
from backend.dependencies import get_graph_retriever
from backend.schemas.repository import (
    FileListResponse,
    RepositoryGraphSummary,
    RepositoryResponse,
)

router = APIRouter(prefix="/repositories", tags=["Repositories"])


@router.get(
    "/{repository_id}",
    response_model=RepositoryResponse,
    summary="Get repository",
    description="Return the repository node for the given ID.",
)
def get_repository(
    repository_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> RepositoryResponse:
    entity = retriever.get_repository(repository_id)
    if entity is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )
    return RepositoryResponse.from_graph_entity(entity)


@router.get(
    "/{repository_id}/files",
    response_model=FileListResponse,
    summary="List repository files",
    description="Return all source files belonging to the repository.",
)
def get_repository_files(
    repository_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> FileListResponse:
    # 404 if repository itself doesn't exist
    repo = retriever.get_repository(repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )
    files = retriever.get_files_in_repository(repository_id)
    return FileListResponse.from_graph_entities(files)


@router.get(
    "/{repository_id}/graph",
    response_model=RepositoryGraphSummary,
    summary="Repository graph summary",
    description=(
        "Return a high-level summary of the repository's graph: "
        "the repository node and all its files."
    ),
)
def get_repository_graph(
    repository_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> RepositoryGraphSummary:
    repo = retriever.get_repository(repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )
    files = retriever.get_files_in_repository(repository_id)
    from backend.schemas.repository import FileResponse

    return RepositoryGraphSummary(
        repository_id=repo.id,
        repository_name=repo.name,
        total_files=len(files),
        files=[FileResponse.from_graph_entity(f) for f in files],
    )
