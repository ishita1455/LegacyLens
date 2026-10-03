"""
tests/e2e/test_hybrid_retrieval_e2e.py
=======================================
E2E tests for the hybrid semantic search endpoint and HybridRetriever.

Test inventory (4 tests):
 1. test_hybrid_retriever_calls_both_stores          — unit-style (no skip guard)
 2. test_hybrid_search_enriches_results_with_graph_context  (@full_stack)
 3. test_hybrid_limit_respected                      (@full_stack)
 4. test_hybrid_limit_51_returns_422                 — no skip guard
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# ---------------------------------------------------------------------------
# Ensure project root is on sys.path
# ---------------------------------------------------------------------------

_HERE = Path(__file__).resolve()
_ROOT = _HERE.parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# ---------------------------------------------------------------------------
# Skip guards and path constants from conftest
# ---------------------------------------------------------------------------

from tests.e2e.conftest import (
    REPO_ROOT,
    SAMPLE_REPO,
    SAMPLE_REPO_STR,
    cleanup_repo,
    full_stack,
)

# ---------------------------------------------------------------------------
# App and dependency imports
# ---------------------------------------------------------------------------

from fastapi.testclient import TestClient

from analyzer.retrieval.graph_retriever import CodeContext, GraphEntity, GraphRetriever
from analyzer.retrieval.hybrid_retriever import HybridRetriever
from analyzer.vectorstore.qdrant_store import VectorSearchResult
from backend.dependencies import (
    get_embedding_client,
    get_graph_retriever,
    get_neo4j_client,
    get_qdrant_store,
)
from backend.main import app

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_REPO_ID = "e2e_hybrid_retrieval_test_repo"


def _apply_mock_overrides():
    """Override all external service dependencies with MagicMocks."""
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
    app.dependency_overrides[get_embedding_client] = lambda: MagicMock()


def _clear_overrides():
    """Remove all dependency overrides."""
    app.dependency_overrides.clear()


def _make_graph_entity(entity_id: str = "entity-123") -> GraphEntity:
    return GraphEntity(
        id=entity_id,
        label="Function",
        properties={
            "name": "calculate",
            "file_path": "utils.py",
            "start_line": 10,
            "end_line": 20,
            "language": "python",
        },
    )


def _make_code_context(entity_id: str = "entity-123") -> CodeContext:
    entity = _make_graph_entity(entity_id)
    return CodeContext(entity=entity)


def _make_vector_search_result(entity_id: str = "entity-123") -> VectorSearchResult:
    return VectorSearchResult(
        chunk_id="chunk-abc",
        entity_id=entity_id,
        score=0.92,
        payload={
            "entity_id": entity_id,
            "entity_name": "calculate",
            "file_path": "utils.py",
            "entity_type": "function",
            "language": "python",
        },
    )


# ---------------------------------------------------------------------------
# Test 1: HybridRetriever calls both stores (pure unit-style, no skip guard)
# ---------------------------------------------------------------------------


def test_hybrid_retriever_calls_both_stores():
    """HybridRetriever.search() must call embed, qdrant.search, and get_code_context.

    Constructs HybridRetriever with three MagicMock dependencies, calls
    search("calculate function", limit=5), and asserts that each collaborator
    was invoked the expected number of times.
    """
    entity_id = "entity-unit-123"

    # --- Set up mocks ---
    mock_embedder = MagicMock()
    mock_embedder.embed.return_value = [0.1] * 1536

    mock_qdrant = MagicMock()
    mock_qdrant.search.return_value = [_make_vector_search_result(entity_id)]

    mock_graph = MagicMock()
    mock_graph.get_code_context.return_value = _make_code_context(entity_id)

    # --- Wire up retriever ---
    retriever = HybridRetriever(
        graph_retriever=mock_graph,
        qdrant_store=mock_qdrant,
        embedding_client=mock_embedder,
    )

    results = retriever.search("calculate function", limit=5)

    # --- Assertions ---
    assert mock_embedder.embed.call_count == 1, (
        "embed() should be called exactly once per search"
    )
    assert mock_qdrant.search.call_count == 1, (
        "qdrant.search() should be called exactly once per search"
    )
    assert mock_graph.get_code_context.call_count >= 1, (
        "get_code_context() should be called at least once (once per hit with entity_id)"
    )

    # Verify the single result is returned correctly
    assert len(results) == 1
    assert results[0].entity_id == entity_id
    assert results[0].score == pytest.approx(0.92)
    assert results[0].context is not None


# ---------------------------------------------------------------------------
# Test 2: Semantic endpoint enriches results with graph context (@full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_hybrid_search_enriches_results_with_graph_context():
    """GET /search/semantic returns results enriched with graph context.

    Indexes SAMPLE_REPO first, then queries the semantic endpoint with
    depth=2. For results with a non-empty entity_id the response schema
    exposes a ``context`` field — asserts the response is well-formed.

    Requires live Neo4j + Qdrant + EMBEDDING_API_KEY.
    """
    from analyzer.graph.neo4j_client import Neo4jClient

    neo4j_client = Neo4jClient(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        username=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
    )
    neo4j_client.connect()

    try:
        with TestClient(app) as client:
            # Index the sample repository first
            resp = client.post(
                f"/repositories/{_REPO_ID}/index",
                json={"path": SAMPLE_REPO_STR},
            )
            assert resp.status_code in (200, 201, 202), (
                f"Indexing failed: {resp.status_code} {resp.text}"
            )

            # Perform semantic search with graph depth=2
            search_resp = client.get(
                "/search/semantic",
                params={
                    "q": "calculate",
                    "depth": 2,
                    "repository_id": _REPO_ID,
                },
            )
            assert search_resp.status_code == 200, (
                f"Semantic search failed: {search_resp.status_code} {search_resp.text}"
            )

            body = search_resp.json()
            assert "items" in body
            assert "count" in body
            assert body["count"] == len(body["items"])

            # For results with a non-empty entity_id the ``context`` key should
            # be present in each item (may be null when graph has no match)
            for item in body["items"]:
                assert "entity_id" in item
                assert "score" in item
                # context key must be present in the schema (can be null)
                assert "context" in item

    finally:
        cleanup_repo(neo4j_client, _REPO_ID)
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 3: Limit is respected (cross-check Property 8, @full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_hybrid_limit_respected():
    """GET /search/semantic?limit=5 returns at most 5 results.

    Cross-checks Property 8: the result count must never exceed the
    requested limit.

    Requires live Neo4j + Qdrant + EMBEDDING_API_KEY.
    """
    from analyzer.graph.neo4j_client import Neo4jClient

    neo4j_client = Neo4jClient(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        username=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
    )
    neo4j_client.connect()

    try:
        with TestClient(app) as client:
            # Index sample repository
            resp = client.post(
                f"/repositories/{_REPO_ID}/index",
                json={"path": SAMPLE_REPO_STR},
            )
            assert resp.status_code in (200, 201, 202), (
                f"Indexing failed: {resp.status_code} {resp.text}"
            )

            # Search with limit=5
            search_resp = client.get(
                "/search/semantic",
                params={
                    "q": "calculate",
                    "limit": 5,
                    "repository_id": _REPO_ID,
                },
            )
            assert search_resp.status_code == 200, (
                f"Semantic search failed: {search_resp.status_code} {search_resp.text}"
            )

            body = search_resp.json()
            items = body["items"]
            assert len(items) <= 5, (
                f"Expected at most 5 results, got {len(items)}"
            )

    finally:
        cleanup_repo(neo4j_client, _REPO_ID)
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 4: limit=51 returns HTTP 422 (no skip guard)
# ---------------------------------------------------------------------------


def test_hybrid_limit_51_returns_422():
    """GET /search/semantic?limit=51 must return HTTP 422 Unprocessable Entity.

    The FastAPI route declares ``le=50`` on the ``limit`` query param, so
    passing 51 must be rejected by the framework before any service is
    contacted.  All external dependencies are mocked so no live services
    are needed.
    """
    try:
        _apply_mock_overrides()

        with TestClient(app) as client:
            resp = client.get(
                "/search/semantic",
                params={"q": "test", "limit": 51},
            )
            assert resp.status_code == 422, (
                f"Expected 422 for limit=51, got {resp.status_code}: {resp.text}"
            )

    finally:
        _clear_overrides()
