"""
Repository endpoints.

GET  /repositories/{repository_id}              â€” fetch repository node
GET  /repositories/{repository_id}/files        â€” list files in repository
GET  /repositories/{repository_id}/graph        â€” repository graph summary
POST /repositories/{repository_id}/index        â€” scan, chunk, embed, upsert into Qdrant
GET  /repositories/{repository_id}/index/status â€” last indexing result
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import List

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import StreamingResponse

from analyzer.graph.builder import build_repository_graph
from analyzer.graph.schema import GraphSchema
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
from backend.utils.path_utils import translate_to_container_path, is_outside_container_mount
from backend.schemas.repository import (
    CreateRepositoryRequest,
    FileListResponse,
    RepositoryGraphSummary,
    RepositoryResponse,
)
from backend.schemas.git import GitHubCloneRequest, CloneResponse, CloneError
from backend.services.git_service import GitService, GitCloneError
from backend.services.indexing_progress_service import run_indexing_with_progress
from backend.schemas.progress import ProgressEvent
import dataclasses
import json

router = APIRouter(prefix="/repositories", tags=["Repositories"])

# In-memory status store: repository_id -> (IndexingStats, timestamp_str)
# LIMITATION: Lost on process restart; not safe for multi-worker deployments.
_STATUS_STORE: dict = {}


# ---------------------------------------------------------------------------
# Dependency injection
# ---------------------------------------------------------------------------


def get_git_service() -> GitService:
    """Dependency injection for GitService."""
    return GitService()


# ---------------------------------------------------------------------------
# GitHub clone endpoint
# ---------------------------------------------------------------------------


@router.post(
    "/clone",
    response_model=CloneResponse,
    status_code=status.HTTP_200_OK,
    summary="Clone GitHub repository",
    description=(
        "Clone a GitHub repository to a local path. "
        "Supports HTTPS and SSH URLs for public and private repositories. "
        "Auto-generates a repository ID from the URL if not provided. "
        "Creates a Repository node in Neo4j after a successful clone."
    ),
    responses={
        409: {"description": "Repository already exists at destination", "model": CloneError},
        422: {"description": "Invalid URL or path", "model": CloneError},
        503: {"description": "Git operation failed (network, auth, etc.)", "model": CloneError},
    },
)
def clone_github_repository(
    body: GitHubCloneRequest,
    git_service: GitService = Depends(get_git_service),
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> CloneResponse:
    """Clone a GitHub repository and register it in the knowledge graph."""
    # Auto-generate repository ID if not provided
    repository_id = body.repository_id or git_service.generate_repository_id(body.github_url)

    try:
        local_path, file_count = git_service.clone_repository(
            github_url=body.github_url,
            destination_path=body.destination_path,
            branch=body.branch,
        )
    except GitCloneError as exc:
        if exc.error_type == "path_exists":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_type": exc.error_type,
                    "detail": exc.detail,
                    "suggestion": exc.suggestion,
                },
            )
        elif exc.error_type == "invalid_path":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_type": exc.error_type,
                    "detail": exc.detail,
                    "suggestion": exc.suggestion,
                },
            )
        else:
            # network, authentication, not_found, branch_not_found, git_error, unexpected
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "error_type": exc.error_type,
                    "detail": exc.detail,
                    "suggestion": exc.suggestion,
                },
            )

    # Create / update the Repository node in Neo4j with github_url and local_path
    client = retriever._client
    create_query = """
    MERGE (r:Repository {id: $repository_id})
    SET r.name = $name,
        r.github_url = $github_url,
        r.local_path = $local_path
    RETURN r
    """
    try:
        client.execute_query(create_query, {
            "repository_id": repository_id,
            "name": git_service.extract_repo_name(body.github_url),
            "github_url": body.github_url,
            "local_path": str(local_path),
        })
    except Exception as exc:
        logger.error("Failed to create Neo4j node for repository '%s': %s", repository_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Repository cloned but failed to register in graph: {exc}",
        ) from exc

    logger.info(
        "clone_github_repository: repository_id=%s cloned to %s (%d files)",
        repository_id,
        local_path,
        file_count,
    )

    return CloneResponse(
        message="Repository cloned successfully",
        repository_id=repository_id,
        local_path=str(local_path),
        files_found=file_count,
        indexing_triggered=False,
    )


# ---------------------------------------------------------------------------
# Repository management
# ---------------------------------------------------------------------------


@router.get(
    "/",
    response_model=List[RepositoryResponse],
    summary="List all repositories",
    description="Return all repositories in the knowledge graph.",
)
def list_repositories(
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> List[RepositoryResponse]:
    """List all repositories."""
    repos = retriever.list_repositories()
    return [RepositoryResponse.from_graph_entity(r) for r in repos]


@router.post(
    "/",
    response_model=RepositoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create repository",
    description="Create a new repository node in the knowledge graph.",
)
def create_repository(
    body: CreateRepositoryRequest,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> RepositoryResponse:
    # Check if repository already exists
    existing = retriever.get_repository(body.repository_id)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Repository '{body.repository_id}' already exists.",
        )

    # Create repository node using the private client
    client = retriever._client
    query = """
    MERGE (r:Repository {id: $repository_id})
    SET r.name = $name,
        r.description = $description
    RETURN r
    """
    try:
        client.execute_query(query, {
            "repository_id": body.repository_id,
            "name": body.name or body.repository_id,
            "description": body.description or "",
        })
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create repository: {exc}",
        )

    return RepositoryResponse(id=body.repository_id, name=body.name or body.repository_id)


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
# SSE Progress Streaming
# ---------------------------------------------------------------------------


def _sse_line(data: dict) -> str:
    """Serialise a dict to an SSE data line."""
    def _default(obj):
        if dataclasses.is_dataclass(obj):
            return dataclasses.asdict(obj)
        raise TypeError(f"Not serializable: {type(obj)}")
    return f"data: {json.dumps(data, default=_default)}\n\n"


@router.get(
    "/{repository_id}/index/progress",
    summary="Stream indexing progress (SSE)",
    description=(
        "Opens a Server-Sent Events stream that emits one JSON event per "
        "indexing stage: scanning -> parsing -> embedding -> graph_building -> complete."
    ),
    response_class=StreamingResponse,
)
def stream_index_progress(
    repository_id: str,
    repository_path: str = Query(..., description="Absolute path to repository"),
    retriever: GraphRetriever = Depends(get_graph_retriever),
    pipeline: IndexingPipeline = Depends(get_indexing_pipeline),
):
    container_path = translate_to_container_path(repository_path)

    if is_outside_container_mount(repository_path):
        def _error():
            yield _sse_line({"stage": "error", "percent": 0,
                             "message": "Path is outside the Docker volume mount.",
                             "errors": ["Path is outside the Docker volume mount."]})
        return StreamingResponse(_error(), media_type="text/event-stream")

    # Ensure repository node exists
    repo = retriever.get_repository(repository_id)
    if repo is None:
        client = retriever._client
        client.execute_query(
            "MERGE (r:Repository {id: $id}) SET r.name = $name",
            {"id": repository_id, "name": repository_id},
        )

    def _gen():
        from analyzer.pipeline.indexing_pipeline import IndexingStats
        
        for event in run_indexing_with_progress(
            repository_id=repository_id,
            repository_path=container_path,
            pipeline=pipeline,
            retriever=retriever,
        ):
            # Store final stats for GET /index/status
            if event.stage == "complete":
                final_stats = IndexingStats(
                    repository_id=repository_id,
                    files_discovered=event.language_breakdown.total if event.language_breakdown else 0,
                    files_processed=event.files_parsed,
                    files_failed=event.files_failed,
                    chunks_created=event.chunks_created,
                    chunks_indexed=event.chunks_indexed,
                    graph_nodes_created=event.graph_nodes,
                    graph_relationships_created=event.graph_edges,
                    errors=event.errors,
                )
                _STATUS_STORE[repository_id] = (
                    final_stats,
                    datetime.now(timezone.utc).isoformat(),
                )
            
            # Convert dataclass to dict
            event_dict = {
                'stage': event.stage,
                'percent': event.percent,
                'message': event.message,
                'files_parsed': event.files_parsed,
                'files_failed': event.files_failed,
                'chunks_created': event.chunks_created,
                'chunks_indexed': event.chunks_indexed,
                'graph_nodes': event.graph_nodes,
                'graph_edges': event.graph_edges,
                'is_warning': event.is_warning,
                'warning_message': event.warning_message,
                'errors': event.errors,
                'skipped_files': [{'path': sf.path, 'reason': sf.reason} for sf in event.skipped_files],
            }
            
            if event.language_breakdown:
                event_dict['language_breakdown'] = {
                    'python': event.language_breakdown.python,
                    'java': event.language_breakdown.java,
                    'other': event.language_breakdown.other,
                    'total': event.language_breakdown.total,
                    'supported': event.language_breakdown.supported,
                }
            
            yield _sse_line(event_dict)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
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
        "Qdrant for semantic search.  Idempotent â€” safe to call multiple times."
    ),
)
def index_repository(
    repository_id: str,
    body: IndexRequest,
    retriever: GraphRetriever = Depends(get_graph_retriever),
    pipeline: IndexingPipeline = Depends(get_indexing_pipeline),
) -> IndexResponse:
    # Create repository if it doesn't exist
    repo = retriever.get_repository(repository_id)
    if repo is None:
        # Create repository node
        client = retriever._client
        create_query = """
        MERGE (r:Repository {id: $repository_id})
        SET r.name = $name
        RETURN r
        """
        try:
            client.execute_query(create_query, {
                "repository_id": repository_id,
                "name": repository_id,
            })
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to create repository: {exc}",
            ) from exc

    # Translate Windows path to container path automatically
    container_path = translate_to_container_path(body.repository_path)

    if is_outside_container_mount(body.repository_path):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Path '{body.repository_path}' is not reachable inside the Docker container. "
                "Only paths under C:\\projects\\ are volume-mounted as /projects/. "
                "Move the repository to C:\\projects\\<repo-name> or update the Docker "
                "volume mount in docker-compose.yml to include your path."
            ),
        )

    # Scan repository files
    try:
        manifest = scan_repository(container_path)
    except RepositoryScanError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Cannot scan repository: {exc}",
        )

    # (a) file_discovery â€” log supported files found
    logger.info(
        "file_discovery: repository_id=%s found %d supported file(s)",
        repository_id,
        len(manifest.supported_files),
    )

    # Extract CIM from python and java files
    files_discovered = len(manifest.supported_files)
    files_failed = 0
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
        except Exception as exc:
            logger.warning("Failed to parse %s: %s", fm.absolute_path, exc)
            files_failed += 1

    # (b) parsing_extraction â€” log parsed vs failed counts
    logger.info(
        "parsing_extraction: repository_id=%s parsed %d file(s), %d failure(s)",
        repository_id,
        len(repo_files),
        files_failed,
    )

    # Run the indexing pipeline
    try:
        # (c) chunking_embedding_upsert start
        logger.info(
            "chunking_embedding_upsert: starting pipeline for repository_id=%s",
            repository_id,
        )
        stats = pipeline.run(repository_id=repository_id, repo_files=repo_files)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Indexing failed.",
        )

    # (d) chunking_embedding_upsert done
    logger.info(
        "chunking_embedding_upsert: done for repository_id=%s â€” "
        "chunks_created=%d chunks_indexed=%d embedding_batches=%d status=%s",
        repository_id,
        stats.chunks_created,
        stats.chunks_indexed,
        stats.embedding_batches,
        stats.status,
    )

    stats.files_discovered = files_discovered
    stats.files_failed = files_failed

    # Build Neo4j graph (only if Qdrant step did not hard-fail)
    if stats.status != "failed":
        try:
            GraphSchema(retriever._client).apply()
            repo_name = container_path.rstrip("/").split("/")[-1] or repository_id
            # (e) graph_build start
            logger.info(
                "graph_build: starting Neo4j graph build for repository_id=%s",
                repository_id,
            )
            graph_stats = build_repository_graph(
                repository_files=repo_files,
                repository_name=repo_name,
                client=retriever._client,
                repository_id=repository_id,
            )
            stats.graph_nodes_created = (
                graph_stats.files_processed
                + graph_stats.classes
                + graph_stats.functions
                + graph_stats.methods
            )
            stats.graph_relationships_created = (
                graph_stats.calls_resolved
                + graph_stats.inheritance_relationships
            )
            # (f) graph_build done
            logger.info(
                "graph_build: done for repository_id=%s â€” "
                "graph_nodes_created=%d graph_relationships_created=%d",
                repository_id,
                stats.graph_nodes_created,
                stats.graph_relationships_created,
            )
        except Exception as exc:
            logger.error("GraphBuilder failed for %s: %s", repository_id, exc)
            stats.errors.append(f"Graph build failed: {exc}")
            if stats.status == "completed":
                stats.status = "partial"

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


@router.delete(
    "/{repository_id}",
    summary="Delete repository",
    description="Delete a repository and all its associated data (Neo4j graph + Qdrant vectors).",
)
def delete_repository(
    repository_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
    pipeline: IndexingPipeline = Depends(get_indexing_pipeline),
) -> dict:
    """Delete repository and all its data."""
    # Check if repository exists
    repo = retriever.get_repository(repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )
    
    try:
        # Delete from Neo4j - remove all nodes and relationships
        client = retriever._client
        delete_query = """
        MATCH (r:Repository {id: $repository_id})
        OPTIONAL MATCH (r)-[:CONTAINS]->(f:File)
        OPTIONAL MATCH (f)-[:DEFINES]->(e)
        DETACH DELETE r, f, e
        """
        client.execute_query(delete_query, {"repository_id": repository_id})
        logger.info(f"Deleted Neo4j data for repository: {repository_id}")
        
        # Delete from Qdrant - remove all vectors
        try:
            from qdrant_client.models import Filter, FieldCondition, MatchValue
            qdrant = pipeline._qdrant_store
            if hasattr(qdrant, '_client') and hasattr(qdrant, '_collection_name'):
                qdrant._client.delete(
                    collection_name=qdrant._collection_name,
                    points_filter=Filter(
                        must=[
                            FieldCondition(
                                key="repository_id",
                                match=MatchValue(value=repository_id)
                            )
                        ]
                    )
                )
                logger.info(f"Deleted Qdrant vectors for repository: {repository_id}")
        except Exception as e:
            logger.warning(f"Failed to delete Qdrant data: {e}")
        
        # Remove from status store
        if repository_id in _STATUS_STORE:
            del _STATUS_STORE[repository_id]
        
        return {
            "message": f"Repository '{repository_id}' deleted successfully",
            "repository_id": repository_id,
        }
    except Exception as exc:
        logger.error(f"Error during deletion: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete repository: {exc}",
        ) from exc


@router.post(
    "/{repository_id}/reindex",
    response_model=IndexResponse,
    summary="Re-index repository",
    description=(
        "Clear all existing data (Neo4j graph + Qdrant vectors) and re-index "
        "the repository from scratch. Useful for debugging or after repository updates."
    ),
)
def reindex_repository(
    repository_id: str,
    body: IndexRequest,
    pipeline: IndexingPipeline = Depends(get_indexing_pipeline),
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> IndexResponse:
    """Clear existing data and re-index repository."""
    # Check if repository exists, if not create it
    repo = retriever.get_repository(repository_id)
    if repo is None:
        logger.info(f"Repository '{repository_id}' not found, creating it...")
        # Create repository node
        client = retriever._client
        create_query = """
        MERGE (r:Repository {id: $repository_id})
        SET r.name = $name
        RETURN r
        """
        try:
            client.execute_query(create_query, {
                "repository_id": repository_id,
                "name": repository_id,
            })
            logger.info(f"Created repository: {repository_id}")
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to create repository: {exc}",
            ) from exc
    
    # Delete all existing data for this repository
    try:
        # Delete from Neo4j - remove all nodes and relationships for this repository
        client = retriever._client
        delete_query = """
        MATCH (r:Repository {id: $repository_id})
        OPTIONAL MATCH (r)-[:CONTAINS]->(f:File)
        OPTIONAL MATCH (f)-[:DEFINES]->(e)
        DETACH DELETE f, e
        """
        client.execute_query(delete_query, {"repository_id": repository_id})
        logger.info(f"Deleted Neo4j data for repository: {repository_id}")
        
        # Delete from Qdrant - remove all vectors for this repository
        try:
            from qdrant_client.models import Filter, FieldCondition, MatchValue
            qdrant = pipeline._qdrant_store
            if hasattr(qdrant, '_client') and hasattr(qdrant, '_collection_name'):
                # Delete all points with this repository_id
                qdrant._client.delete(
                    collection_name=qdrant._collection_name,
                    points_filter=Filter(
                        must=[
                            FieldCondition(
                                key="repository_id",
                                match=MatchValue(value=repository_id)
                            )
                        ]
                    )
                )
                logger.info(f"Deleted Qdrant vectors for repository: {repository_id}")
        except Exception as e:
            logger.warning(f"Failed to delete Qdrant data: {e}")
            # Continue anyway - Neo4j cleanup is more critical
    except Exception as exc:
        logger.error(f"Error during cleanup: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to clear existing data: {exc}",
        ) from exc
    
    # Now proceed with normal indexing
    return index_repository(repository_id, body, retriever, pipeline)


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
