"""
Repository endpoints.

GET  /repositories/{repository_id}              — fetch repository node
GET  /repositories/{repository_id}/files        — list files in repository
GET  /repositories/{repository_id}/graph        — repository graph summary
POST /repositories/{repository_id}/index        — scan, chunk, embed, upsert into Qdrant
GET  /repositories/{repository_id}/index/status — last indexing result
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status

from analyzer.ingestion.scanner import RepositoryScanError, scan_repository
from analyzer.parsers import parse_java, parse_python
from analyzer.extraction import extract_java, extract_python
from analyzer.pipeline.indexing_pipeline import IndexingPipeline
from analyzer.retrieval.graph_retriever import GraphRetriever
from backend.dependencies import get_graph_retriever, get_indexing_pipeline
from backend.schemas.indexing import (
    IndexRequest,
    IndexResponse,
    IndexStatistics,
    IndexStatusResponse,
)
from backend.schemas.repository import (
    FileListResponse,
    RepositoryGraphSummary,
    RepositoryResponse,
)

router = APIRouter(prefix="/repositories", tags=["Repositories"])

# In-memory status store: repository_id -> (IndexingStats, timestamp_str)
# LIMITATION: Lost on process restart; not safe for multi-worker deployments.
_STATUS_STORE: dict = {}


# ---------------------------------------------------------------------------
# Existing endpoints
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Indexing endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/{repository_id}/index",
    response_model=IndexResponse,
    summary="Index repository into Qdrant",
    description=(
        "Scan, chunk, embed and upsert the repository's source code into "
        "Qdrant for semantic search.  Idempotent — safe to call multiple times."
    ),
)
def index_repository(
    repository_id: str,
    body: IndexRequest,
    retriever: GraphRetriever = Depends(get_graph_retriever),
    pipeline: IndexingPipeline = Depends(get_indexing_pipeline),
) -> IndexResponse:
    # 404 if repo not in Neo4j graph
    repo = retriever.get_repository(repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )

    # Scan repository files
    try:
        manifest = scan_repository(body.repository_path)
    except RepositoryScanError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Cannot scan repository: {exc}",
        )

    # Extract CIM from python and java files
    repo_files = []
    for fm in manifest.supported_files:
        if fm.language not in ("python", "java"):
            continue
        try:
            src = open(fm.absolute_path, "rb").read()
            if fm.language == "python":
                pr = parse_python(src)
                rf = extract_python(pr, file_path=fm.absolute_path, file_id=fm.sha256)
            else:
                pr = parse_java(src)
                rf = extract_java(pr, file_path=fm.absolute_path, file_id=fm.sha256)
            repo_files.append(rf)
        except Exception:
            pass  # skip unparseable files silently

    # Run the indexing pipeline
    try:
        stats = pipeline.run(repository_id=repository_id, repo_files=repo_files)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Indexing failed.",
        )

    # Store status for GET /index/status
    now = datetime.now(timezone.utc).isoformat()
    _STATUS_STORE[repository_id] = (stats, now)

    message = (
        "Indexing complete."
        if stats.status == "completed"
        else f"Indexing {stats.status}."
    )
    return IndexResponse(
        message=message,
        statistics=IndexStatistics.from_indexing_stats(stats),
    )


@router.get(
    "/{repository_id}/index/status",
    response_model=IndexStatusResponse,
    summary="Get indexing status",
    description="Return the most recent indexing result for the repository.",
)
def get_index_status(
    repository_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> IndexStatusResponse:
    repo = retriever.get_repository(repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )

    entry = _STATUS_STORE.get(repository_id)
    if entry is None:
        return IndexStatusResponse(
            repository_id=repository_id,
            last_indexed_at=None,
            last_result=None,
            message="Repository has not been indexed yet.",
        )

    stats, timestamp = entry
    return IndexStatusResponse(
        repository_id=repository_id,
        last_indexed_at=timestamp,
        last_result=IndexStatistics.from_indexing_stats(stats),
        message=f"Last indexed at {timestamp}. Status: {stats.status}.",
    )
