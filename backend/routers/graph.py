"""
Graph / entity endpoints.

GET /graph/entity/{entity_id}              — fetch any entity by ID
GET /graph/entity/{entity_id}/context      — full CodeContext bundle
GET /graph/entity/{entity_id}/callers      — direct callers
GET /graph/entity/{entity_id}/callees      — direct callees
GET /graph/entity/{entity_id}/dependencies — transitive callees (up to 5 hops)
GET /graph/entity/{entity_id}/dependents   — transitive callers (up to 5 hops)
GET /graph/entity/{entity_id}/related      — all reachable code within N hops
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from analyzer.retrieval.graph_retriever import GraphRetriever
from backend.dependencies import get_graph_retriever
from backend.schemas.graph import (
    CodeContextResponse,
    EntityListResponse,
    EntityResponse,
)

router = APIRouter(prefix="/graph", tags=["Graph"])

# Depth is capped at 5 to prevent runaway graph traversal.
_MAX_DEPTH = 5
_MIN_DEPTH = 1

DepthQuery = Annotated[
    int,
    Query(ge=_MIN_DEPTH, le=_MAX_DEPTH, description="Traversal depth (1–5)."),
]


def _resolve_entity(entity_id: str, retriever: GraphRetriever) -> EntityResponse:
    """Try all entity types and return the first match, or raise 404."""
    entity = (
        retriever.get_method(entity_id)
        or retriever.get_function(entity_id)
        or retriever.get_class(entity_id)
        or retriever.get_file(entity_id)
        or retriever.get_repository(entity_id)
    )
    if entity is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Entity '{entity_id}' not found.",
        )
    return EntityResponse.from_graph_entity(entity)


@router.get(
    "/entities",
    response_model=EntityListResponse,
    summary="List all entities",
    description="List all entities in the graph, optionally filtered by repository.",
)
def list_entities(
    repository_id: str | None = Query(None, description="Filter by repository ID"),
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> EntityListResponse:
    entities = retriever.list_all_entities(repository_id=repository_id)
    return EntityListResponse.from_graph_entities(entities)


@router.get(
    "/entity/{entity_id}",
    response_model=EntityResponse,
    summary="Get entity by ID",
    description=(
        "Resolve any entity (Class, Function, Method, File, or Repository) "
        "by its stable SHA-256-derived ID."
    ),
)
def get_entity(
    entity_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> EntityResponse:
    return _resolve_entity(entity_id, retriever)


@router.get(
    "/entity/{entity_id}/context",
    response_model=CodeContextResponse,
    summary="Get entity code context",
    description=(
        "Return a structured context bundle containing the entity, its file, "
        "its class (if a method), its methods (if a class), inheritance "
        "parents/children, callers, callees, and related entities reachable "
        "within ``depth`` CALLS hops."
    ),
)
def get_entity_context(
    entity_id: str,
    depth: DepthQuery = 2,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> CodeContextResponse:
    ctx = retriever.get_code_context(entity_id, max_depth=depth)
    if ctx.entity is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Entity '{entity_id}' not found.",
        )
    return CodeContextResponse.from_code_context(ctx)


@router.get(
    "/entity/{entity_id}/callers",
    response_model=EntityListResponse,
    summary="Get direct callers",
    description="Return all entities that directly call this entity (incoming CALLS edges).",
)
def get_callers(
    entity_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> EntityListResponse:
    # Verify entity exists first
    _resolve_entity(entity_id, retriever)
    return EntityListResponse.from_graph_entities(retriever.get_callers(entity_id))


@router.get(
    "/entity/{entity_id}/callees",
    response_model=EntityListResponse,
    summary="Get direct callees",
    description="Return all entities directly called by this entity (outgoing CALLS edges).",
)
def get_callees(
    entity_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> EntityListResponse:
    _resolve_entity(entity_id, retriever)
    return EntityListResponse.from_graph_entities(retriever.get_callees(entity_id))


@router.get(
    "/entity/{entity_id}/dependencies",
    response_model=EntityListResponse,
    summary="Get transitive dependencies",
    description="Return all entities this entity transitively depends on (outgoing CALLS, up to 5 hops).",
)
def get_dependencies(
    entity_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> EntityListResponse:
    _resolve_entity(entity_id, retriever)
    return EntityListResponse.from_graph_entities(retriever.get_dependencies(entity_id))


@router.get(
    "/entity/{entity_id}/dependents",
    response_model=EntityListResponse,
    summary="Get transitive dependents",
    description="Return all entities that transitively depend on this entity (incoming CALLS, up to 5 hops).",
)
def get_dependents(
    entity_id: str,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> EntityListResponse:
    _resolve_entity(entity_id, retriever)
    return EntityListResponse.from_graph_entities(retriever.get_dependents(entity_id))


@router.get(
    "/entity/{entity_id}/related",
    response_model=EntityListResponse,
    summary="Get related code",
    description=(
        "Return all code entities reachable within ``depth`` CALLS hops "
        "(both directions combined)."
    ),
)
def get_related(
    entity_id: str,
    depth: DepthQuery = 1,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> EntityListResponse:
    _resolve_entity(entity_id, retriever)
    return EntityListResponse.from_graph_entities(
        retriever.get_related_code(entity_id, depth=depth)
    )
