"""
tests/e2e/test_reindexing_e2e.py
=================================
E2E tests verifying that indexing and re-indexing are idempotent — no
duplicate Neo4j nodes or Qdrant vectors accumulate across multiple runs.

Test inventory (4 main + 2 property-based):
 1. test_index_twice_same_neo4j_node_count          (@neo4j_available)
 2. test_index_twice_same_qdrant_point_count         (@full_stack)
 3. test_reindex_clears_before_reinserting           (@neo4j_available)
 4. test_reindex_twice_same_graph_nodes_created      (@neo4j_available)
 5. test_qdrant_reindex_idempotency                  (PBT, @full_stack)
 6. test_neo4j_reindex_idempotency                   (PBT, @neo4j_available)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from hypothesis import HealthCheck, given
from hypothesis import settings as h_settings
from hypothesis import strategies as st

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
    neo4j_available,
    _neo4j_available,
    _qdrant_available,
    _embedding_configured,
)

# ---------------------------------------------------------------------------
# App and dependency imports
# ---------------------------------------------------------------------------

from fastapi.testclient import TestClient

from analyzer.graph.builder import GraphStats, build_repository_graph
from analyzer.pipeline.indexing_pipeline import IndexingStats
from backend.dependencies import (
    get_embedding_client,
    get_graph_retriever,
    get_indexing_pipeline,
    get_neo4j_client,
    get_qdrant_store,
)
from backend.main import app
from backend.routers import repositories as repo_router

# ---------------------------------------------------------------------------
# Helper: live Neo4jClient
# ---------------------------------------------------------------------------


def _get_neo4j_client():
    """Return a live Neo4jClient using environment variables."""
    from analyzer.graph.neo4j_client import Neo4jClient

    return Neo4jClient(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        username=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
    )


# ---------------------------------------------------------------------------
# Helper: Qdrant store pointed at the configured collection
# ---------------------------------------------------------------------------


def _make_qdrant_store():
    from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore

    return QdrantStore(
        QdrantConfig(
            url=os.environ.get("QDRANT_URL", "http://localhost:6333"),
            api_key=os.environ.get("QDRANT_API_KEY") or None,
            collection_name=os.environ.get("QDRANT_COLLECTION", "legacylens_code"),
            vector_size=int(os.environ.get("EMBEDDING_DIMENSION", "1536")),
        )
    )


# ---------------------------------------------------------------------------
# Helper: count Qdrant points for a repository_id
# ---------------------------------------------------------------------------


def _qdrant_point_count(repo_id: str) -> int:
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    qdrant = _make_qdrant_store()
    qdrant_client = qdrant._get_client()
    collection_name = os.environ.get("QDRANT_COLLECTION", "legacylens_code")

    scroll_filter = Filter(
        must=[
            FieldCondition(
                key="repository_id",
                match=MatchValue(value=repo_id),
            )
        ]
    )
    points, _ = qdrant_client.scroll(
        collection_name=collection_name,
        scroll_filter=scroll_filter,
        with_payload=False,
        limit=500,
    )
    return len(points)


# ---------------------------------------------------------------------------
# Helper: count Neo4j nodes reachable from a Repository node
# ---------------------------------------------------------------------------


def _count_neo4j_nodes(client, repo_id: str) -> int:
    results = client.execute_query(
        "MATCH (r:Repository {id: $id})-[:CONTAINS*0..2]->(n) RETURN count(n) AS cnt",
        {"id": repo_id},
    )
    return results[0]["cnt"] if results else 0


# ---------------------------------------------------------------------------
# Helper: build a mock pipeline that returns a completed IndexingStats
# ---------------------------------------------------------------------------


def _make_mock_pipeline(repo_id: str):
    mock = MagicMock()
    mock.run.return_value = IndexingStats(
        repository_id=repo_id,
        files_processed=4,
        chunks_created=10,
        chunks_indexed=10,
        embedding_batches=1,
        status="completed",
        errors=[],
    )
    return mock


# ---------------------------------------------------------------------------
# Helper: apply dependency overrides for Neo4j-only (mocked Qdrant) tests
# ---------------------------------------------------------------------------


def _apply_neo4j_overrides(neo4j_client, real_retriever, mock_pipeline):
    """Override dependencies to use real Neo4j with mocked Qdrant/embedder."""
    app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
    app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
    app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
    app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
    app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline


def _clear_overrides():
    """Remove all dependency overrides and wipe the status store."""
    app.dependency_overrides.clear()
    repo_router._STATUS_STORE.clear()


# ---------------------------------------------------------------------------
# Test 1: indexing twice yields same graph_nodes_created (@neo4j_available)
# ---------------------------------------------------------------------------


@neo4j_available
def test_index_twice_same_neo4j_node_count():
    """POST /repositories/{id}/index twice → equal graph_nodes_created both times.

    Verifies Neo4j MERGE semantics prevent duplicate node accumulation.

    Validates: Requirements 16.1 — Property 10
    """
    repo_id = "e2e_reindex_neo4j_idempotent"
    neo4j_client = _get_neo4j_client()
    neo4j_client.connect()

    from analyzer.retrieval.graph_retriever import GraphRetriever

    real_retriever = GraphRetriever(neo4j_client)
    mock_pipeline = _make_mock_pipeline(repo_id)

    try:
        _apply_neo4j_overrides(neo4j_client, real_retriever, mock_pipeline)

        tc = TestClient(app, raise_server_exceptions=False)

        # First index
        resp1 = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert resp1.status_code == 200, f"First index failed: {resp1.text}"
        nodes_first = resp1.json()["statistics"]["graph_nodes_created"]

        # Second index — same repo_id, same path
        resp2 = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert resp2.status_code == 200, f"Second index failed: {resp2.text}"
        nodes_second = resp2.json()["statistics"]["graph_nodes_created"]

        assert nodes_first == nodes_second, (
            f"graph_nodes_created changed between runs: "
            f"first={nodes_first}, second={nodes_second}. "
            "Neo4j graph is accumulating duplicate nodes."
        )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 2: indexing twice yields same Qdrant point count (@full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_index_twice_same_qdrant_point_count():
    """POST /repositories/{id}/index twice → equal Qdrant point count both times.

    IndexingPipeline calls delete_by_repository before upserting, so the
    count should be stable across multiple runs.

    Validates: Requirements 8.5, 16.2 — Property 3
    """
    from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig
    from analyzer.pipeline.indexing_pipeline import IndexingPipeline
    from analyzer.retrieval.graph_retriever import GraphRetriever
    from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore

    repo_id = "e2e_reindex_qdrant_idempotent"

    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_pwd = os.environ.get("NEO4J_PASSWORD", "")
    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    api_key = os.environ.get("EMBEDDING_API_KEY")
    model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))
    collection = "legacylens_e2e_reindex_qdrant"

    from analyzer.graph.neo4j_client import Neo4jClient

    neo4j_client = Neo4jClient(uri=neo4j_uri, username=neo4j_user, password=neo4j_pwd)
    neo4j_client.connect()
    real_retriever = GraphRetriever(neo4j_client)

    qdrant_cfg = QdrantConfig(url=qdrant_url, collection_name=collection, vector_size=dim)
    real_qdrant = QdrantStore(qdrant_cfg)
    embed_cfg = EmbeddingConfig(api_key=api_key, model=model, dimension=dim)
    real_embedder = EmbeddingClient(embed_cfg)
    real_pipeline = IndexingPipeline(qdrant_store=real_qdrant, embedding_client=real_embedder)

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: real_qdrant
        app.dependency_overrides[get_embedding_client] = lambda: real_embedder
        app.dependency_overrides[get_indexing_pipeline] = lambda: real_pipeline

        tc = TestClient(app, raise_server_exceptions=False)

        # First index
        resp1 = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert resp1.status_code == 200, f"First index failed: {resp1.text}"

        count_after_first = _qdrant_point_count_in_collection(repo_id, real_qdrant, collection)

        # Second index — same repo_id, same path
        resp2 = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert resp2.status_code == 200, f"Second index failed: {resp2.text}"

        count_after_second = _qdrant_point_count_in_collection(repo_id, real_qdrant, collection)

        assert count_after_first == count_after_second, (
            f"Qdrant point count changed between runs: "
            f"first={count_after_first}, second={count_after_second}. "
            "Re-indexing is accumulating duplicate vectors."
        )
        assert count_after_first >= 1, (
            "Expected at least 1 Qdrant point after indexing SAMPLE_REPO"
        )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        try:
            real_qdrant._get_client().delete_collection(collection)
        except Exception:
            pass
        neo4j_client.close()


def _qdrant_point_count_in_collection(repo_id: str, qdrant_store, collection_name: str) -> int:
    """Count Qdrant points for repo_id in the given collection."""
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    qdrant_client = qdrant_store._get_client()
    scroll_filter = Filter(
        must=[
            FieldCondition(
                key="repository_id",
                match=MatchValue(value=repo_id),
            )
        ]
    )
    points, _ = qdrant_client.scroll(
        collection_name=collection_name,
        scroll_filter=scroll_filter,
        with_payload=False,
        limit=500,
    )
    return len(points)


# ---------------------------------------------------------------------------
# Test 3: reindex clears before reinserting (@neo4j_available)
# ---------------------------------------------------------------------------


@neo4j_available
def test_reindex_clears_before_reinserting():
    """POST /repositories/{id}/reindex → graph_nodes_created equals a fresh first index.

    The reindex endpoint deletes all existing data before re-indexing, so the
    resulting graph_nodes_created count must equal what a plain first-time
    index produces (no accumulation from the prior state).

    Validates: Requirements 16.3
    """
    repo_id = "e2e_reindex_clear_test"
    neo4j_client = _get_neo4j_client()
    neo4j_client.connect()

    from analyzer.retrieval.graph_retriever import GraphRetriever

    real_retriever = GraphRetriever(neo4j_client)
    mock_pipeline = _make_mock_pipeline(repo_id)

    try:
        _apply_neo4j_overrides(neo4j_client, real_retriever, mock_pipeline)

        tc = TestClient(app, raise_server_exceptions=False)

        # Establish baseline: first-time index
        resp_first = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert resp_first.status_code == 200, f"First index failed: {resp_first.text}"
        nodes_first = resp_first.json()["statistics"]["graph_nodes_created"]

        # Reindex — should clear and re-create
        resp_reindex = tc.post(
            f"/repositories/{repo_id}/reindex",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert resp_reindex.status_code == 200, f"Reindex failed: {resp_reindex.text}"
        nodes_reindex = resp_reindex.json()["statistics"]["graph_nodes_created"]

        assert nodes_reindex == nodes_first, (
            f"graph_nodes_created after reindex ({nodes_reindex}) does not equal "
            f"first-time index ({nodes_first}). "
            "Reindex may have accumulated duplicate nodes or failed to clear."
        )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 4: reindex twice yields same graph_nodes_created (@neo4j_available)
# ---------------------------------------------------------------------------


@neo4j_available
def test_reindex_twice_same_graph_nodes_created():
    """POST /repositories/{id}/reindex twice → equal graph_nodes_created both times.

    Validates: Requirements 16.4
    """
    repo_id = "e2e_reindex_twice_test"
    neo4j_client = _get_neo4j_client()
    neo4j_client.connect()

    from analyzer.retrieval.graph_retriever import GraphRetriever

    real_retriever = GraphRetriever(neo4j_client)
    mock_pipeline = _make_mock_pipeline(repo_id)

    try:
        _apply_neo4j_overrides(neo4j_client, real_retriever, mock_pipeline)

        tc = TestClient(app, raise_server_exceptions=False)

        # First reindex (also acts as the initial index)
        resp1 = tc.post(
            f"/repositories/{repo_id}/reindex",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert resp1.status_code == 200, f"First reindex failed: {resp1.text}"
        nodes_first = resp1.json()["statistics"]["graph_nodes_created"]

        # Second reindex
        resp2 = tc.post(
            f"/repositories/{repo_id}/reindex",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert resp2.status_code == 200, f"Second reindex failed: {resp2.text}"
        nodes_second = resp2.json()["statistics"]["graph_nodes_created"]

        assert nodes_first == nodes_second, (
            f"graph_nodes_created changed between reindex calls: "
            f"first={nodes_first}, second={nodes_second}. "
            "Reindex is not idempotent."
        )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        neo4j_client.close()


# ===========================================================================
# Property-Based Tests
# ===========================================================================


# ---------------------------------------------------------------------------
# 4.8.1 — Property 3: Qdrant idempotency — re-indexing does not accumulate
# ---------------------------------------------------------------------------


@full_stack
@h_settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    file_contents=st.lists(
        st.text(min_size=1, max_size=200),
        min_size=1,
        max_size=5,
    )
)
def test_qdrant_reindex_idempotency(file_contents):
    """Property 3: Qdrant re-indexing does not accumulate duplicate points.

    For any fixed repository_id and file content set, two consecutive
    IndexingPipeline.run() calls must produce the same Qdrant point count.

    Feature: step-11-e2e-system-verification, Property 3
    Validates: Requirements 8.5, 16.2
    """
    if not (_qdrant_available() and _embedding_configured()):
        return  # skip gracefully when full stack is unavailable

    from analyzer.chunking.chunker import CodeChunker
    from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig
    from analyzer.models.code_intelligence import EntityType, RepositoryFile
    from analyzer.pipeline.indexing_pipeline import IndexingPipeline
    from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    repo_id = "e2e_pbt_qdrant_idempotent"
    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    api_key = os.environ.get("EMBEDDING_API_KEY")
    model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))
    collection = "legacylens_pbt_qdrant_idem"

    qdrant_cfg = QdrantConfig(url=qdrant_url, collection_name=collection, vector_size=dim)
    real_qdrant = QdrantStore(qdrant_cfg)
    embed_cfg = EmbeddingConfig(api_key=api_key, model=model, dimension=dim)
    real_embedder = EmbeddingClient(embed_cfg)
    pipeline = IndexingPipeline(qdrant_store=real_qdrant, embedding_client=real_embedder)

    # Build minimal RepositoryFile objects from the generated file_contents
    repo_files = []
    for idx, content in enumerate(file_contents):
        rf = RepositoryFile(
            id=f"pbt_file_{idx:04d}",
            entity_type=EntityType.FILE,
            file_path=f"/pbt/file_{idx}.py",
            language="python",
            imports=[],
            classes=[],
            functions=[],
        )
        repo_files.append(rf)

    try:
        # First run
        stats1 = pipeline.run(repository_id=repo_id, repo_files=repo_files)

        qdrant_client = real_qdrant._get_client()
        scroll_filter = Filter(
            must=[FieldCondition(key="repository_id", match=MatchValue(value=repo_id))]
        )
        points1, _ = qdrant_client.scroll(
            collection_name=collection,
            scroll_filter=scroll_filter,
            with_payload=False,
            limit=500,
        )
        count1 = len(points1)

        # Second run with identical input
        stats2 = pipeline.run(repository_id=repo_id, repo_files=repo_files)

        points2, _ = qdrant_client.scroll(
            collection_name=collection,
            scroll_filter=scroll_filter,
            with_payload=False,
            limit=500,
        )
        count2 = len(points2)

        assert count1 == count2, (
            f"Qdrant point count changed between runs: "
            f"first={count1}, second={count2}. "
            f"Re-indexing accumulated duplicates."
        )

    finally:
        try:
            real_qdrant._get_client().delete_collection(collection)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 4.8.2 — Property 10: Neo4j indexing idempotency — no duplicate nodes
# ---------------------------------------------------------------------------


@neo4j_available
@h_settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    file_contents=st.lists(
        st.text(min_size=1, max_size=200),
        min_size=1,
        max_size=5,
    )
)
def test_neo4j_reindex_idempotency(file_contents):
    """Property 10: Neo4j re-indexing does not create duplicate nodes.

    For any fixed repository_id, calling build_repository_graph() twice
    must produce the same node count as calling it once, because the builder
    uses MERGE semantics.

    Feature: step-11-e2e-system-verification, Property 10
    Validates: Requirements 16.1
    """
    if not _neo4j_available():
        return  # skip gracefully

    from analyzer.models.code_intelligence import EntityType, RepositoryFile

    repo_id = "e2e_pbt_neo4j_idempotent"
    neo4j_client = _get_neo4j_client()
    neo4j_client.connect()

    # Build minimal RepositoryFile objects from the generated file_contents
    repo_files = []
    for idx, content in enumerate(file_contents):
        rf = RepositoryFile(
            id=f"pbt_neo4j_{idx:04d}",
            entity_type=EntityType.FILE,
            file_path=f"/pbt/neo4j_file_{idx}.py",
            language="python",
            imports=[],
            classes=[],
            functions=[],
        )
        repo_files.append(rf)

    try:
        # First build
        build_repository_graph(
            repository_files=repo_files,
            repository_name="pbt_repo",
            client=neo4j_client,
            repository_id=repo_id,
        )
        count_after_first = _count_neo4j_nodes(neo4j_client, repo_id)

        # Second build — MERGE semantics must prevent accumulation
        build_repository_graph(
            repository_files=repo_files,
            repository_name="pbt_repo",
            client=neo4j_client,
            repository_id=repo_id,
        )
        count_after_second = _count_neo4j_nodes(neo4j_client, repo_id)

        assert count_after_first == count_after_second, (
            f"Neo4j node count changed after second build_repository_graph call: "
            f"first={count_after_first}, second={count_after_second}. "
            "Graph builder is not using MERGE semantics correctly."
        )

    finally:
        cleanup_repo(neo4j_client, repo_id)
        neo4j_client.close()
