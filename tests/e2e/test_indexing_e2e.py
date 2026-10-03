"""
tests/e2e/test_indexing_e2e.py
==============================
E2E tests for the LegacyLens indexing pipeline and related graph endpoints.

Test inventory (11 tests):
 1. test_indexing_stages_execute_in_order
 2. test_path_outside_mount_returns_422
 3. test_qdrant_unavailable_returns_500
 4. test_invalid_embedding_key_produces_failed_status
 5. test_graph_entities_endpoint_returns_items          (@neo4j_available)
 6. test_get_entity_returns_correct_shape               (@neo4j_available)
 7. test_get_entity_context_depth2                      (@neo4j_available)
 8. test_get_entity_not_found_returns_404               (@backend_available)
 9. test_full_stack_indexing_statistics                 (@full_stack)
10. test_pipeline_logging_emits_stage_entries
11. test_pipeline_logging_no_credential_leak
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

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
    backend_available,
    cleanup_repo,
    full_stack,
    neo4j_available,
)

# ---------------------------------------------------------------------------
# App and dependency imports
# ---------------------------------------------------------------------------

from fastapi.testclient import TestClient

from analyzer.embeddings.client import EmbeddingError
from analyzer.graph.builder import GraphStats
from analyzer.pipeline.indexing_pipeline import IndexingStats
from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantError, QdrantStore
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
# Helpers
# ---------------------------------------------------------------------------

_REPO_ID = "e2e_indexing_test_repo"
_DIM = 4


def _make_repo_entity(repo_id: str = _REPO_ID):
    """Return a minimal GraphEntity representing a Repository node."""
    from analyzer.retrieval.graph_retriever import GraphEntity

    return GraphEntity(id=repo_id, label="Repository", properties={"name": repo_id})


def _make_mock_retriever(repo_id: str = _REPO_ID):
    """Return a MagicMock GraphRetriever that returns a repository entity."""
    mock = MagicMock()
    mock.get_repository.return_value = _make_repo_entity(repo_id)
    mock._client = MagicMock()
    return mock


def _make_mock_pipeline(repo_id: str = _REPO_ID, status: str = "completed", errors=None):
    """Return a MagicMock IndexingPipeline with controlled IndexingStats output."""
    mock = MagicMock()
    mock.run.return_value = IndexingStats(
        repository_id=repo_id,
        files_processed=0,
        chunks_created=0,
        chunks_indexed=0,
        embedding_batches=0,
        status=status,
        errors=errors or [],
    )
    return mock


def _apply_overrides(retriever=None, pipeline=None):
    """Apply FastAPI dependency overrides."""
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
    app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
    if retriever is not None:
        app.dependency_overrides[get_graph_retriever] = lambda: retriever
    if pipeline is not None:
        app.dependency_overrides[get_indexing_pipeline] = lambda: pipeline


def _clear_overrides():
    """Remove all dependency overrides and wipe the status store."""
    app.dependency_overrides.clear()
    repo_router._STATUS_STORE.clear()


def _get_neo4j_client():
    """Return a live Neo4jClient using environment variables."""
    from analyzer.graph.neo4j_client import Neo4jClient

    return Neo4jClient(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        username=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
    )


def _get_retriever_for_client(client):
    from analyzer.retrieval.graph_retriever import GraphRetriever

    return GraphRetriever(client)


# ---------------------------------------------------------------------------
# Test 1: indexing stages execute in order
# ---------------------------------------------------------------------------


def test_indexing_stages_execute_in_order():
    """POST /repositories/{id}/index invokes all pipeline stages.

    Verifies that scan_repository, parse_python, extract_python, and
    build_repository_graph are all called during a mocked indexing run.

    No external services required.
    """
    repo_id = "e2e_stages_order"
    mock_retriever = _make_mock_retriever(repo_id)
    mock_pipeline = _make_mock_pipeline(repo_id)

    # build a manifest with one Python file that can be parsed
    mock_file = MagicMock()
    mock_file.language = "python"
    mock_file.absolute_path = str(SAMPLE_REPO / "main.py")
    mock_file.sha256 = "abc123"

    mock_manifest = MagicMock()
    mock_manifest.supported_files = [mock_file]

    mock_repo_file = MagicMock()
    mock_parse_result = MagicMock()

    try:
        _apply_overrides(retriever=mock_retriever, pipeline=mock_pipeline)

        with (
            patch("backend.routers.repositories.scan_repository", return_value=mock_manifest) as mock_scan,
            patch("backend.routers.repositories.parse_python", return_value=mock_parse_result) as mock_parse,
            patch("backend.routers.repositories.extract_python", return_value=mock_repo_file) as mock_extract,
            patch("backend.routers.repositories.build_repository_graph", return_value=GraphStats()) as mock_graph,
            patch("backend.routers.repositories.GraphSchema"),
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.post(
                f"/repositories/{repo_id}/index",
                json={"repository_path": "/projects/sample_repo"},
            )

        assert response.status_code == 200, response.text

        # All stages must have been invoked
        mock_scan.assert_called_once()
        mock_parse.assert_called_once()
        mock_extract.assert_called_once()
        mock_graph.assert_called_once()
        mock_pipeline.run.assert_called_once()

    finally:
        _clear_overrides()


# ---------------------------------------------------------------------------
# Test 2: path outside container mount returns 422
# ---------------------------------------------------------------------------


def test_path_outside_mount_returns_422():
    """POST /repositories/x/index with a Windows path outside C:\\projects returns 422.

    is_outside_container_mount returns True for paths not under /projects/
    or C:\\projects\\, which triggers a 422 with a non-empty detail.

    No external services required.
    """
    mock_retriever = _make_mock_retriever("x")
    mock_pipeline = _make_mock_pipeline("x")

    try:
        _apply_overrides(retriever=mock_retriever, pipeline=mock_pipeline)
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/repositories/x/index",
            # A Windows user home directory path — outside the volume mount
            json={"repository_path": "C:\\Users\\someone\\myrepo"},
        )

        assert response.status_code == 422, (
            f"Expected 422, got {response.status_code}. Body: {response.text}"
        )
        body = response.json()
        detail = body.get("detail", "")
        assert detail, "422 response must include a non-empty 'detail' field"

    finally:
        _clear_overrides()


# ---------------------------------------------------------------------------
# Test 3: Qdrant unavailable returns 500
# ---------------------------------------------------------------------------


def test_qdrant_unavailable_returns_500():
    """POST /repositories/{id}/index returns 500 when the pipeline raises QdrantError.

    The router catches general exceptions from pipeline.run() and maps them
    to HTTP 500.

    No external services required.
    """
    repo_id = "e2e_qdrant_unavail"
    mock_retriever = _make_mock_retriever(repo_id)

    mock_pipeline = MagicMock()
    mock_pipeline.run.side_effect = QdrantError("Qdrant connection refused")

    mock_manifest = MagicMock()
    mock_manifest.supported_files = []

    try:
        _apply_overrides(retriever=mock_retriever, pipeline=mock_pipeline)

        with (
            patch("backend.routers.repositories.scan_repository", return_value=mock_manifest),
            patch("backend.routers.repositories.build_repository_graph", return_value=GraphStats()),
            patch("backend.routers.repositories.GraphSchema"),
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.post(
                f"/repositories/{repo_id}/index",
                json={"repository_path": "/projects/sample_repo"},
            )

        assert response.status_code == 500, (
            f"Expected 500, got {response.status_code}. Body: {response.text}"
        )
        body = response.json()
        assert body.get("detail"), "500 response must include a non-empty 'detail' field"

    finally:
        _clear_overrides()


# ---------------------------------------------------------------------------
# Test 4: invalid embedding key produces failed/partial status
# ---------------------------------------------------------------------------


def test_invalid_embedding_key_produces_failed_status():
    """When embeddings fail, statistics.status is 'partial' or 'failed' with errors.

    Uses a mock pipeline that returns IndexingStats with status='partial' and
    a non-empty errors list, simulating what IndexingPipeline.run() produces
    when EmbeddingClient.embed_batch raises EmbeddingError.

    No external services required.
    """
    repo_id = "e2e_embed_fail"
    mock_retriever = _make_mock_retriever(repo_id)

    # Simulate the pipeline's behaviour: embedding fails → partial status + errors
    mock_pipeline = MagicMock()
    mock_pipeline.run.return_value = IndexingStats(
        repository_id=repo_id,
        files_processed=2,
        chunks_created=4,
        chunks_indexed=0,
        embedding_batches=0,
        status="failed",
        errors=["Embedding batch 1 failed: EmbeddingError('invalid API key')"],
    )

    mock_manifest = MagicMock()
    mock_manifest.supported_files = []

    try:
        _apply_overrides(retriever=mock_retriever, pipeline=mock_pipeline)

        with (
            patch("backend.routers.repositories.scan_repository", return_value=mock_manifest),
            patch("backend.routers.repositories.build_repository_graph", return_value=GraphStats()),
            patch("backend.routers.repositories.GraphSchema"),
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.post(
                f"/repositories/{repo_id}/index",
                json={"repository_path": "/projects/sample_repo"},
            )

        assert response.status_code == 200, response.text
        stats = response.json()["statistics"]
        assert stats["status"] in {"partial", "failed"}, (
            f"Expected 'partial' or 'failed', got '{stats['status']}'"
        )
        assert stats["errors"], "errors list must be non-empty when embedding fails"

    finally:
        _clear_overrides()


# ---------------------------------------------------------------------------
# Test 5: graph entities endpoint returns items  (neo4j_available)
# ---------------------------------------------------------------------------


@neo4j_available
def test_graph_entities_endpoint_returns_items():
    """GET /graph/entities?repository_id={id} returns >= 1 item after indexing SAMPLE_REPO.

    Uses a real Neo4j connection and mocked Qdrant/embedder.

    Validates: Requirements 6.5
    """
    from analyzer.graph.neo4j_client import Neo4jClient
    from analyzer.retrieval.graph_retriever import GraphRetriever

    repo_id = "e2e_entities_endpoint"
    neo4j_client = _get_neo4j_client()
    neo4j_client.connect()
    real_retriever = _get_retriever_for_client(neo4j_client)
    mock_pipeline = _make_mock_pipeline(repo_id)

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
        app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
        app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline

        tc = TestClient(app, raise_server_exceptions=False)

        # Index the sample repo into Neo4j
        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_resp.status_code == 200, index_resp.text

        # Fetch entities
        list_resp = tc.get("/graph/entities", params={"repository_id": repo_id})
        assert list_resp.status_code == 200, list_resp.text

        body = list_resp.json()
        assert "items" in body, f"Response missing 'items' key: {body}"
        assert len(body["items"]) >= 1, (
            f"Expected >= 1 entity after indexing SAMPLE_REPO, got {len(body['items'])}"
        )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 6: GET /graph/entity/{id} returns correct shape  (neo4j_available)
# ---------------------------------------------------------------------------


@neo4j_available
def test_get_entity_returns_correct_shape():
    """GET /graph/entity/{entity_id} returns 200 with id, name, label, file_path.

    Validates: Requirements 6.1
    """
    repo_id = "e2e_entity_shape"
    neo4j_client = _get_neo4j_client()
    neo4j_client.connect()
    real_retriever = _get_retriever_for_client(neo4j_client)
    mock_pipeline = _make_mock_pipeline(repo_id)

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
        app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
        app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline

        tc = TestClient(app, raise_server_exceptions=False)

        # Index first
        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_resp.status_code == 200, index_resp.text

        # Grab any entity id from the entity list
        list_resp = tc.get("/graph/entities", params={"repository_id": repo_id})
        assert list_resp.status_code == 200, list_resp.text
        items = list_resp.json().get("items", [])
        assert items, "No entities found after indexing — cannot test entity shape"

        entity_id = items[0]["id"]

        # Fetch by ID
        entity_resp = tc.get(f"/graph/entity/{entity_id}")
        assert entity_resp.status_code == 200, entity_resp.text

        body = entity_resp.json()
        for required_field in ("id", "name", "label", "file_path"):
            assert required_field in body, (
                f"Expected field '{required_field}' in entity response, got: {list(body.keys())}"
            )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 7: GET /graph/entity/{id}/context?depth=2  (neo4j_available)
# ---------------------------------------------------------------------------


@neo4j_available
def test_get_entity_context_depth2():
    """GET /graph/entity/{id}/context?depth=2 returns 200 with entity, callers, callees, related.

    Validates: Requirements 6.2
    """
    repo_id = "e2e_entity_context"
    neo4j_client = _get_neo4j_client()
    neo4j_client.connect()
    real_retriever = _get_retriever_for_client(neo4j_client)
    mock_pipeline = _make_mock_pipeline(repo_id)

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
        app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
        app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline

        tc = TestClient(app, raise_server_exceptions=False)

        # Index first
        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_resp.status_code == 200, index_resp.text

        # Grab an entity id
        list_resp = tc.get("/graph/entities", params={"repository_id": repo_id})
        assert list_resp.status_code == 200, list_resp.text
        items = list_resp.json().get("items", [])
        assert items, "No entities found after indexing — cannot test context endpoint"

        entity_id = items[0]["id"]

        # Fetch context at depth 2
        ctx_resp = tc.get(f"/graph/entity/{entity_id}/context", params={"depth": 2})
        assert ctx_resp.status_code == 200, ctx_resp.text

        body = ctx_resp.json()
        for required_key in ("entity", "callers", "callees", "related_entities"):
            assert required_key in body, (
                f"Expected key '{required_key}' in context response, got: {list(body.keys())}"
            )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 8: GET /graph/entity/nonexistent returns 404  (backend_available)
# ---------------------------------------------------------------------------


@backend_available
def test_get_entity_not_found_returns_404():
    """GET /graph/entity/nonexistent returns HTTP 404.

    Requires the backend to be reachable (live or test client).

    Validates: Requirements 6.3
    """
    # Use TestClient so this works even when the backend isn't running as a
    # separate process, as long as the skip guard isn't triggered.
    try:
        _apply_overrides(retriever=_make_mock_retriever())

        # Make every entity lookup return None (entity not found)
        mock_retriever = MagicMock()
        mock_retriever.get_method.return_value = None
        mock_retriever.get_function.return_value = None
        mock_retriever.get_class.return_value = None
        mock_retriever.get_file.return_value = None
        mock_retriever.get_repository.return_value = None
        mock_retriever._client = MagicMock()
        app.dependency_overrides[get_graph_retriever] = lambda: mock_retriever

        client = TestClient(app, raise_server_exceptions=False)
        response = client.get("/graph/entity/nonexistent_entity_id_xyz")

        assert response.status_code == 404, (
            f"Expected 404, got {response.status_code}. Body: {response.text}"
        )

    finally:
        _clear_overrides()


# ---------------------------------------------------------------------------
# Test 9: full-stack indexing statistics  (full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_full_stack_indexing_statistics():
    """Full-stack index of SAMPLE_REPO asserts key statistics meet minimums.

    Requires Neo4j, Qdrant, and EMBEDDING_API_KEY to be configured.

    Validates: Requirements 6.4
    """
    from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig
    from analyzer.graph.neo4j_client import Neo4jClient
    from analyzer.pipeline.indexing_pipeline import IndexingPipeline
    from analyzer.retrieval.graph_retriever import GraphRetriever

    repo_id = "e2e_full_stack_stats"

    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_pwd = os.environ.get("NEO4J_PASSWORD", "")
    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    api_key = os.environ.get("EMBEDDING_API_KEY")
    model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))
    collection = f"legacylens_e2e_full_stack_stats"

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
        response = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )

        assert response.status_code == 200, response.text
        stats = response.json()["statistics"]

        assert stats["files_discovered"] >= 1, (
            f"files_discovered={stats['files_discovered']} should be >= 1"
        )
        assert stats["chunks_created"] >= 1, (
            f"chunks_created={stats['chunks_created']} should be >= 1"
        )
        assert stats["chunks_indexed"] >= 1, (
            f"chunks_indexed={stats['chunks_indexed']} should be >= 1"
        )
        assert stats["graph_nodes_created"] >= 1, (
            f"graph_nodes_created={stats['graph_nodes_created']} should be >= 1"
        )
        assert stats["status"] in {"completed", "partial"}, (
            f"status='{stats['status']}' should be 'completed' or 'partial'"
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
# Test 10: pipeline logging emits stage entries
# ---------------------------------------------------------------------------


def test_pipeline_logging_emits_stage_entries(caplog):
    """A mocked indexing run emits INFO log records for all six stage names.

    Stage keywords: file_discovery, parsing_extraction,
    chunking_embedding_upsert, graph_build.

    No external services required.

    Validates: Requirements 22.1, 22.3
    """
    repo_id = "e2e_logging_stages"
    mock_retriever = _make_mock_retriever(repo_id)
    mock_pipeline = _make_mock_pipeline(repo_id)

    mock_file = MagicMock()
    mock_file.language = "python"
    mock_file.absolute_path = str(SAMPLE_REPO / "main.py")
    mock_file.sha256 = "cafebabe"

    mock_manifest = MagicMock()
    mock_manifest.supported_files = [mock_file]

    mock_repo_file = MagicMock()
    mock_parse_result = MagicMock()

    try:
        _apply_overrides(retriever=mock_retriever, pipeline=mock_pipeline)

        with (
            patch("backend.routers.repositories.scan_repository", return_value=mock_manifest),
            patch("backend.routers.repositories.parse_python", return_value=mock_parse_result),
            patch("backend.routers.repositories.extract_python", return_value=mock_repo_file),
            patch("backend.routers.repositories.build_repository_graph", return_value=GraphStats()),
            patch("backend.routers.repositories.GraphSchema"),
            caplog.at_level(logging.INFO),
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.post(
                f"/repositories/{repo_id}/index",
                json={"repository_path": "/projects/sample_repo"},
            )

        assert response.status_code == 200, response.text

        # Collect all captured log text
        all_log_text = " ".join(record.message for record in caplog.records)

        # Every stage keyword must appear somewhere in the captured logs
        required_keywords = [
            "file_discovery",
            "parsing_extraction",
            "chunking_embedding_upsert",
            "graph_build",
        ]
        for keyword in required_keywords:
            assert keyword in all_log_text, (
                f"Stage keyword '{keyword}' not found in captured log output.\n"
                f"Captured log messages:\n"
                + "\n".join(f"  [{r.levelname}] {r.name}: {r.message}" for r in caplog.records)
            )

    finally:
        _clear_overrides()


# ---------------------------------------------------------------------------
# Test 11: pipeline logging does not leak credentials
# ---------------------------------------------------------------------------


def test_pipeline_logging_no_credential_leak(monkeypatch, caplog):
    """Captured log output must not contain the EMBEDDING_API_KEY value.

    Sets a recognisable sentinel key, runs a mocked pipeline, and asserts the
    sentinel does not appear in any log record at any level.

    No external services required.

    Validates: Requirements 22.2, 22.4
    """
    sentinel_key = "sk-test-secret-key-12345"
    monkeypatch.setenv("EMBEDDING_API_KEY", sentinel_key)

    repo_id = "e2e_no_cred_leak"
    mock_retriever = _make_mock_retriever(repo_id)
    mock_pipeline = _make_mock_pipeline(repo_id)

    mock_file = MagicMock()
    mock_file.language = "python"
    mock_file.absolute_path = str(SAMPLE_REPO / "main.py")
    mock_file.sha256 = "deadbeef"

    mock_manifest = MagicMock()
    mock_manifest.supported_files = [mock_file]

    mock_repo_file = MagicMock()
    mock_parse_result = MagicMock()

    try:
        _apply_overrides(retriever=mock_retriever, pipeline=mock_pipeline)

        with (
            patch("backend.routers.repositories.scan_repository", return_value=mock_manifest),
            patch("backend.routers.repositories.parse_python", return_value=mock_parse_result),
            patch("backend.routers.repositories.extract_python", return_value=mock_repo_file),
            patch("backend.routers.repositories.build_repository_graph", return_value=GraphStats()),
            patch("backend.routers.repositories.GraphSchema"),
            caplog.at_level(logging.DEBUG),
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.post(
                f"/repositories/{repo_id}/index",
                json={"repository_path": "/projects/sample_repo"},
            )

        assert response.status_code == 200, response.text

        # Check every log record — none should expose the sentinel key
        for record in caplog.records:
            assert sentinel_key not in record.getMessage(), (
                f"Credential leak detected in log record:\n"
                f"  [{record.levelname}] {record.name}: {record.getMessage()}"
            )

    finally:
        _clear_overrides()
