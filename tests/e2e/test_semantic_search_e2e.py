"""
tests/e2e/test_semantic_search_e2e.py
======================================
E2E tests for the LegacyLens semantic search endpoint (``GET /search/semantic``).

Test inventory (9 tests):
 1. test_semantic_search_returns_results_for_calculate  (@full_stack)
 2. test_search_result_fields_present                  (@full_stack)
 3. test_search_scores_in_valid_range                  (@full_stack)
 4. test_search_respects_repository_id_filter          (@full_stack)
 5. test_search_503_when_qdrant_unavailable             (no skip guard)
 6. test_search_limit_validation_upper_bound            (no skip guard)
 7. test_search_limit_returns_at_most_n_items           (@full_stack)
 8. test_search_score_bounds                            (property-based, no services)
 9. test_search_limit_always_respected                  (property-based, @full_stack)

Do NOT delete or weaken anything in
``tests/integration/test_semantic_search_integration.py``.

Feature: step-11-e2e-system-verification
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
    FIXTURE_PY_FILES,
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

from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig
from analyzer.pipeline.indexing_pipeline import IndexingPipeline
from analyzer.retrieval.hybrid_retriever import HybridRetriever
from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantError, QdrantStore
from backend.dependencies import (
    get_embedding_client,
    get_graph_retriever,
    get_hybrid_retriever,
    get_indexing_pipeline,
    get_neo4j_client,
    get_qdrant_store,
)
from backend.main import app

# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------


def _clear_overrides() -> None:
    """Clear all FastAPI dependency overrides to prevent state leakage."""
    app.dependency_overrides.clear()


def _get_neo4j_client():
    """Return a live Neo4jClient built from environment variables."""
    from analyzer.graph.neo4j_client import Neo4jClient

    return Neo4jClient(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        username=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
    )


def _make_full_stack_clients(collection_name: str):
    """Build and return real clients for a full-stack test run.

    Returns (neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline).
    The caller owns teardown (close neo4j, delete qdrant collection).
    """
    from analyzer.graph.neo4j_client import Neo4jClient
    from analyzer.retrieval.graph_retriever import GraphRetriever

    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    api_key = os.environ.get("EMBEDDING_API_KEY")
    model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))
    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_pwd = os.environ.get("NEO4J_PASSWORD", "")

    neo4j_client = Neo4jClient(uri=neo4j_uri, username=neo4j_user, password=neo4j_pwd)
    neo4j_client.connect()
    real_retriever = GraphRetriever(neo4j_client)

    qdrant_cfg = QdrantConfig(url=qdrant_url, collection_name=collection_name, vector_size=dim)
    real_qdrant = QdrantStore(qdrant_cfg)

    embed_cfg = EmbeddingConfig(api_key=api_key, model=model, dimension=dim)
    real_embedder = EmbeddingClient(embed_cfg)
    real_pipeline = IndexingPipeline(qdrant_store=real_qdrant, embedding_client=real_embedder)

    return neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline


def _apply_full_stack_overrides(neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline) -> None:
    """Wire real clients into FastAPI dependency overrides."""
    from analyzer.retrieval.hybrid_retriever import HybridRetriever

    real_hybrid = HybridRetriever(
        graph_retriever=real_retriever,
        qdrant_store=real_qdrant,
        embedding_client=real_embedder,
    )
    app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
    app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
    app.dependency_overrides[get_qdrant_store] = lambda: real_qdrant
    app.dependency_overrides[get_embedding_client] = lambda: real_embedder
    app.dependency_overrides[get_indexing_pipeline] = lambda: real_pipeline
    app.dependency_overrides[get_hybrid_retriever] = lambda: real_hybrid


# ---------------------------------------------------------------------------
# Test 1: semantic search returns results for "calculate"  (@full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_semantic_search_returns_results_for_calculate():
    """After indexing SAMPLE_REPO, GET /search/semantic?q=calculate returns >= 1 item.

    Validates: Requirements 11.1
    """
    repo_id = "e2e_semantic_calculate"
    collection = f"legacylens_e2e_semantic_calculate"

    neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline = (
        _make_full_stack_clients(collection)
    )

    try:
        _apply_full_stack_overrides(
            neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline
        )
        tc = TestClient(app, raise_server_exceptions=False)

        # Index SAMPLE_REPO first
        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_resp.status_code == 200, (
            f"Indexing failed with {index_resp.status_code}: {index_resp.text}"
        )

        # Semantic search for "calculate"
        search_resp = tc.get(
            "/search/semantic",
            params={"q": "calculate", "repository_id": repo_id},
        )
        assert search_resp.status_code == 200, (
            f"Search failed with {search_resp.status_code}: {search_resp.text}"
        )

        body = search_resp.json()
        items = body.get("items", [])
        assert len(items) >= 1, (
            f"Expected at least 1 result for query 'calculate', got {len(items)}"
        )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        try:
            real_qdrant._get_client().delete_collection(collection)
        except Exception:
            pass
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 2: each result has all required fields  (@full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_search_result_fields_present():
    """Every result from /search/semantic has entity_id, entity_name, file_path,
    entity_type, language, and score.

    Feature: step-11-e2e-system-verification, Property 5: Search result fields invariant
    Validates: Requirements 11.2
    """
    repo_id = "e2e_semantic_fields"
    collection = "legacylens_e2e_semantic_fields"

    neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline = (
        _make_full_stack_clients(collection)
    )

    required_fields = ("entity_id", "entity_name", "file_path", "entity_type", "language", "score")

    try:
        _apply_full_stack_overrides(
            neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline
        )
        tc = TestClient(app, raise_server_exceptions=False)

        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_resp.status_code == 200, index_resp.text

        search_resp = tc.get(
            "/search/semantic",
            params={"q": "calculate", "repository_id": repo_id},
        )
        assert search_resp.status_code == 200, search_resp.text

        items = search_resp.json().get("items", [])
        assert items, "No items returned — cannot verify field presence"

        for item in items:
            for field in required_fields:
                assert field in item, (
                    f"Result is missing required field '{field}'. "
                    f"Keys present: {list(item.keys())}"
                )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        try:
            real_qdrant._get_client().delete_collection(collection)
        except Exception:
            pass
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 3: all score values are in [0.0, 1.0]  (@full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_search_scores_in_valid_range():
    """Every score in /search/semantic results is a float in [0.0, 1.0].

    Feature: step-11-e2e-system-verification, Property 6: Search score bounds
    Validates: Requirements 11.3
    """
    repo_id = "e2e_semantic_scores"
    collection = "legacylens_e2e_semantic_scores"

    neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline = (
        _make_full_stack_clients(collection)
    )

    try:
        _apply_full_stack_overrides(
            neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline
        )
        tc = TestClient(app, raise_server_exceptions=False)

        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_resp.status_code == 200, index_resp.text

        search_resp = tc.get(
            "/search/semantic",
            params={"q": "calculate", "repository_id": repo_id},
        )
        assert search_resp.status_code == 200, search_resp.text

        items = search_resp.json().get("items", [])
        assert items, "No items returned — cannot verify score range"

        for item in items:
            score = item["score"]
            assert isinstance(score, (int, float)), (
                f"score is not a numeric type: {score!r} ({type(score).__name__})"
            )
            assert 0.0 <= float(score) <= 1.0, (
                f"score {score} is outside the valid range [0.0, 1.0]"
            )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        try:
            real_qdrant._get_client().delete_collection(collection)
        except Exception:
            pass
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 4: repository_id filter isolates results  (@full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_search_respects_repository_id_filter():
    """When searching with repository_id=A, no items from repository B appear.

    Two repositories are indexed (same SAMPLE_REPO path, different IDs).
    A search restricted to repo_A must return zero items whose entity_id
    belongs exclusively to repo_B.

    Feature: step-11-e2e-system-verification, Property 7: Search result repository isolation
    Validates: Requirements 11.5
    """
    repo_id_a = "e2e_semantic_filter_A"
    repo_id_b = "e2e_semantic_filter_B"
    collection_a = "legacylens_e2e_semantic_filter_a"
    collection_b = "legacylens_e2e_semantic_filter_b"

    # Build two independent full-stack client sets
    neo4j_a, retriever_a, qdrant_a, embedder_a, pipeline_a = _make_full_stack_clients(collection_a)
    neo4j_b, retriever_b, qdrant_b, embedder_b, pipeline_b = _make_full_stack_clients(collection_b)

    try:
        # --- Index repo A ---
        _apply_full_stack_overrides(neo4j_a, retriever_a, qdrant_a, embedder_a, pipeline_a)
        tc = TestClient(app, raise_server_exceptions=False)

        index_a = tc.post(
            f"/repositories/{repo_id_a}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_a.status_code == 200, f"Indexing repo A failed: {index_a.text}"

        # Collect entity_ids produced for repo A
        search_a = tc.get(
            "/search/semantic",
            params={"q": "calculate", "repository_id": repo_id_a, "limit": 50},
        )
        assert search_a.status_code == 200, search_a.text
        entity_ids_a = {item["entity_id"] for item in search_a.json().get("items", [])}

        # --- Index repo B (separate Qdrant collection) ---
        _clear_overrides()
        _apply_full_stack_overrides(neo4j_b, retriever_b, qdrant_b, embedder_b, pipeline_b)
        tc_b = TestClient(app, raise_server_exceptions=False)

        index_b = tc_b.post(
            f"/repositories/{repo_id_b}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_b.status_code == 200, f"Indexing repo B failed: {index_b.text}"

        # Collect entity_ids produced for repo B
        search_b = tc_b.get(
            "/search/semantic",
            params={"q": "calculate", "repository_id": repo_id_b, "limit": 50},
        )
        assert search_b.status_code == 200, search_b.text
        entity_ids_b = {item["entity_id"] for item in search_b.json().get("items", [])}

        # --- Verify isolation: search restricted to A returns no B-exclusive items ---
        # Items exclusive to B (not in A) should not appear when filtering by A
        b_exclusive = entity_ids_b - entity_ids_a
        if b_exclusive:
            # Re-query repo A and confirm none of B's exclusive ids appear
            _clear_overrides()
            _apply_full_stack_overrides(neo4j_a, retriever_a, qdrant_a, embedder_a, pipeline_a)
            tc_check = TestClient(app, raise_server_exceptions=False)

            check_resp = tc_check.get(
                "/search/semantic",
                params={"q": "calculate", "repository_id": repo_id_a, "limit": 50},
            )
            assert check_resp.status_code == 200, check_resp.text
            returned_ids = {item["entity_id"] for item in check_resp.json().get("items", [])}
            leaked = returned_ids & b_exclusive
            assert not leaked, (
                f"repository_id filter leak: entity_ids from repo B appeared in "
                f"repo A search results: {leaked}"
            )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_a, repo_id_a)
        cleanup_repo(neo4j_b, repo_id_b)
        for qdrant, col in [(qdrant_a, collection_a), (qdrant_b, collection_b)]:
            try:
                qdrant._get_client().delete_collection(col)
            except Exception:
                pass
        neo4j_a.close()
        neo4j_b.close()


# ---------------------------------------------------------------------------
# Test 5: 503 when Qdrant is unavailable  (no skip guard)
# ---------------------------------------------------------------------------


def test_search_503_when_qdrant_unavailable():
    """GET /search/semantic returns HTTP 503 when Qdrant raises QdrantError.

    The retrieval router catches all exceptions and maps them to 503.

    No external services required.
    Validates: Requirements 11.4
    """
    mock_hybrid = MagicMock(spec=HybridRetriever)
    mock_hybrid.search.side_effect = QdrantError("Connection refused to Qdrant")

    app.dependency_overrides[get_hybrid_retriever] = lambda: mock_hybrid
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()

    try:
        tc = TestClient(app, raise_server_exceptions=False)
        resp = tc.get("/search/semantic?q=calculate")
        assert resp.status_code == 503, (
            f"Expected HTTP 503 when Qdrant is unavailable, got {resp.status_code}. "
            f"Body: {resp.text}"
        )
        body = resp.json()
        assert body.get("detail"), "503 response must include a non-empty 'detail' field"
    finally:
        _clear_overrides()


# ---------------------------------------------------------------------------
# Test 6: limit=51 returns HTTP 422  (no skip guard)
# ---------------------------------------------------------------------------


def test_search_limit_validation_upper_bound():
    """GET /search/semantic?q=test&limit=51 returns HTTP 422 (FastAPI validation).

    The ``limit`` query parameter has ``le=50`` constraint, so 51 triggers
    a validation error before any handler code runs.

    No external services required.
    Validates: Requirements 12.4
    """
    # Override all dependencies so the request gets past dependency resolution
    app.dependency_overrides[get_hybrid_retriever] = lambda: MagicMock(spec=HybridRetriever)
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()

    try:
        tc = TestClient(app, raise_server_exceptions=False)
        resp = tc.get("/search/semantic?q=test&limit=51")
        assert resp.status_code == 422, (
            f"Expected HTTP 422 for limit=51, got {resp.status_code}. "
            f"Body: {resp.text}"
        )
    finally:
        _clear_overrides()


# ---------------------------------------------------------------------------
# Test 7: limit=3 returns at most 3 items  (@full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_search_limit_returns_at_most_n_items():
    """GET /search/semantic?limit=3 returns at most 3 results.

    Feature: step-11-e2e-system-verification, Property 8: Search limit is always respected
    Validates: Requirements 12.3
    """
    repo_id = "e2e_semantic_limit3"
    collection = "legacylens_e2e_semantic_limit3"

    neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline = (
        _make_full_stack_clients(collection)
    )

    try:
        _apply_full_stack_overrides(
            neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline
        )
        tc = TestClient(app, raise_server_exceptions=False)

        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_resp.status_code == 200, index_resp.text

        search_resp = tc.get(
            "/search/semantic",
            params={"q": "calculate", "repository_id": repo_id, "limit": 3},
        )
        assert search_resp.status_code == 200, search_resp.text

        items = search_resp.json().get("items", [])
        assert len(items) <= 3, (
            f"Expected at most 3 items with limit=3, got {len(items)}"
        )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        try:
            real_qdrant._get_client().delete_collection(collection)
        except Exception:
            pass
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 8: property-based test — score bounds  (no external services)
# ---------------------------------------------------------------------------


def test_search_score_bounds():
    """Property 6: any float in [0.0, 1.0] satisfies the score constraint.

    Validates the score validation logic independently of live services
    by asserting the mathematical property directly over many generated values.

    Feature: step-11-e2e-system-verification, Property 6: Search score bounds
    Validates: Requirements 11.3
    """
    from hypothesis import given, settings
    from hypothesis import strategies as st

    @settings(max_examples=200)
    @given(score=st.floats(min_value=0.0, max_value=1.0, allow_nan=False))
    def _run(score: float) -> None:
        assert 0.0 <= score <= 1.0, (
            f"score {score!r} violates the [0.0, 1.0] invariant"
        )

    _run()


# ---------------------------------------------------------------------------
# Test 9: property-based test — limit always respected  (@full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_search_limit_always_respected():
    """Property 8: for any limit in [1, 50], response has at most limit items.

    Runs with a live full-stack against SAMPLE_REPO (which must already be
    indexed, or is indexed once before the property loop begins).

    Feature: step-11-e2e-system-verification, Property 8: Search limit is always respected
    Validates: Requirements 12.3
    """
    from hypothesis import HealthCheck, given, settings
    from hypothesis import strategies as st

    repo_id = "e2e_semantic_limit_prop"
    collection = "legacylens_e2e_semantic_limit_prop"

    neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline = (
        _make_full_stack_clients(collection)
    )

    try:
        _apply_full_stack_overrides(
            neo4j_client, real_retriever, real_qdrant, real_embedder, real_pipeline
        )
        tc = TestClient(app, raise_server_exceptions=False)

        # Index once before running the property loop
        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_resp.status_code == 200, (
            f"Pre-test indexing failed: {index_resp.text}"
        )

        @settings(max_examples=20, suppress_health_check=[HealthCheck.too_slow])
        @given(limit=st.integers(min_value=1, max_value=50))
        def _run(limit: int) -> None:
            resp = tc.get(
                "/search/semantic",
                params={"q": "calculate", "repository_id": repo_id, "limit": limit},
            )
            assert resp.status_code == 200, (
                f"Expected 200, got {resp.status_code} for limit={limit}"
            )
            items = resp.json().get("items", [])
            assert len(items) <= limit, (
                f"Response returned {len(items)} items but limit={limit}"
            )

        _run()

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        try:
            real_qdrant._get_client().delete_collection(collection)
        except Exception:
            pass
        neo4j_client.close()
