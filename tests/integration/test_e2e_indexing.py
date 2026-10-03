"""
End-to-end integration tests for the LegacyLens indexing pipeline.

Skip helpers follow the same pattern as test_indexing_pipeline_integration.py:
- neo4j_only  — skipped when Neo4j is unreachable
- full_stack  — skipped when Neo4j, Qdrant, or EMBEDDING_API_KEY are unavailable

Test coverage:
1. files_discovered >= files_processed  — mocks only, no live services
2. Every scanned file has a File node    — neo4j_only
3. Neo4j indexing is idempotent          — neo4j_only
4. graph_nodes_created > 0 for non-empty repo — neo4j_only
5. Full indexing round-trip sample_repo  — full_stack
6. Semantic search returns results       — full_stack
7. Entity list returns model class       — neo4j_only
8. Reindex idempotency                   — neo4j_only
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from analyzer.pipeline.indexing_pipeline import IndexingStats
from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore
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
# Sample fixture path
# ---------------------------------------------------------------------------

SAMPLE_REPO_PATH = str(HERE.parent.parent / "fixtures" / "sample_repo")
FIXTURE_FILES = ["main.py", "utils.py", "models.py", "services.py"]

# ---------------------------------------------------------------------------
# Skip helpers  (same pattern as test_indexing_pipeline_integration.py)
# ---------------------------------------------------------------------------


def _qdrant_available() -> bool:
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    try:
        s = QdrantStore(QdrantConfig(url=url, vector_size=3))
        return s.health_check()
    except Exception:
        return False


def _embedding_configured() -> bool:
    return bool(os.environ.get("EMBEDDING_API_KEY", "").strip())


def _neo4j_available() -> bool:
    from analyzer.graph.neo4j_client import Neo4jClient

    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    user = os.environ.get("NEO4J_USERNAME", "neo4j")
    pwd = os.environ.get("NEO4J_PASSWORD", "neo4j")
    try:
        c = Neo4jClient(uri=uri, username=user, password=pwd)
        c.connect()
        c.verify_connectivity()
        c.close()
        return True
    except Exception:
        return False


neo4j_only = pytest.mark.skipif(
    not _neo4j_available(),
    reason="Neo4j not reachable",
)

full_stack = pytest.mark.skipif(
    not (_neo4j_available() and _qdrant_available() and _embedding_configured()),
    reason="Neo4j, Qdrant, or EMBEDDING_API_KEY not available",
)

# ---------------------------------------------------------------------------
# Helpers shared by mock-based tests
# ---------------------------------------------------------------------------

_TEST_COLLECTION = "legacylens_e2e_test"
_DIM = 4
_REPO_ID = "e2e_test_repo"


def _make_repo_entity(repo_id=_REPO_ID):
    from analyzer.retrieval.graph_retriever import GraphEntity

    return GraphEntity(id=repo_id, label="Repository", properties={"name": repo_id})


def _client_with_overrides(retriever_mock=None, pipeline_mock=None):
    """Return a TestClient with dependency overrides applied."""
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    if retriever_mock is not None:
        app.dependency_overrides[get_graph_retriever] = lambda: retriever_mock
    app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
    app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
    if pipeline_mock is not None:
        app.dependency_overrides[get_indexing_pipeline] = lambda: pipeline_mock
    return TestClient(app, raise_server_exceptions=False)


def _clear_overrides():
    app.dependency_overrides.clear()
    repo_router._STATUS_STORE.clear()


# ---------------------------------------------------------------------------
# Neo4j live helpers
# ---------------------------------------------------------------------------


def _get_neo4j_client():
    from analyzer.graph.neo4j_client import Neo4jClient

    return Neo4jClient(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        username=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", "neo4j"),
    )


def _cleanup_neo4j(client, repository_id: str) -> None:
    """Remove all graph nodes created for *repository_id*."""
    client.execute_query(
        """
        MATCH (r:Repository {id: $repo_id})
        OPTIONAL MATCH (r)-[:CONTAINS]->(f:File)
        OPTIONAL MATCH (f)-[:DEFINES]->(e)
        DETACH DELETE r, f, e
        """,
        {"repo_id": repository_id},
    )


def _get_retriever_for_neo4j(client):
    from analyzer.retrieval.graph_retriever import GraphRetriever

    return GraphRetriever(client)


# ---------------------------------------------------------------------------
# 1. files_discovered >= files_processed  (mocks only)
# ---------------------------------------------------------------------------


class TestFilesDiscoveredInvariant:
    """Property: statistics.files_discovered >= statistics.files_processed
    for any mix of valid and invalid files.

    Uses the FastAPI TestClient with mocked scan_repository and pipeline so
    no external services are needed.

    Validates: Requirements 2.9, 3.2
    """

    def setup_method(self):
        _clear_overrides()

    def teardown_method(self):
        _clear_overrides()

    def _run_index(self, n_discovered: int, n_processed: int):
        """Helper: POST /repositories/.../index with controlled counts."""
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_retriever._client = MagicMock()

        mock_pipeline = MagicMock()
        mock_pipeline.run.return_value = IndexingStats(
            repository_id=_REPO_ID,
            files_processed=n_processed,
            chunks_created=0,
            chunks_indexed=0,
            embedding_batches=0,
            status="completed",
            errors=[],
        )

        # Build a manifest with n_discovered supported files
        supported_files = [MagicMock(language="go") for _ in range(n_discovered)]
        mock_manifest = MagicMock()
        mock_manifest.supported_files = supported_files

        from analyzer.graph.builder import GraphStats

        with patch("backend.routers.repositories.scan_repository",
                   return_value=mock_manifest), \
             patch("backend.routers.repositories.build_repository_graph",
                   return_value=GraphStats()), \
             patch("backend.routers.repositories.GraphSchema"):
            client = _client_with_overrides(mock_retriever, mock_pipeline)
            response = client.post(
                f"/repositories/{_REPO_ID}/index",
                json={"repository_path": "/projects/sample_repo"},
            )

        return response

    @pytest.mark.parametrize("n_discovered,n_processed", [
        (5, 5),   # no failures
        (5, 4),   # one failure
        (5, 0),   # all fail
        (0, 0),   # empty repo
        (1, 1),   # single file success
    ])
    def test_files_discovered_gte_files_processed(self, n_discovered, n_processed):
        """statistics.files_discovered >= statistics.files_processed for all cases."""
        response = self._run_index(n_discovered, n_processed)
        assert response.status_code == 200, response.text
        stats = response.json()["statistics"]
        assert stats["files_discovered"] >= stats["files_processed"], (
            f"files_discovered={stats['files_discovered']} < "
            f"files_processed={stats['files_processed']}"
        )

    def test_files_discovered_equals_manifest_length(self):
        """files_discovered must equal len(manifest.supported_files) exactly."""
        response = self._run_index(n_discovered=7, n_processed=5)
        assert response.status_code == 200
        assert response.json()["statistics"]["files_discovered"] == 7


# ---------------------------------------------------------------------------
# 2. Every scanned file has a File node  (neo4j_only)
# ---------------------------------------------------------------------------


@neo4j_only
def test_every_scanned_file_has_file_node():
    """After indexing, Neo4j has File nodes for all successfully parsed files.

    Property: len(retriever.list_all_entities(repo_id)) >= number of parsed files.

    Validates: Requirements 2.1, 2.2
    """
    from analyzer.graph.builder import build_repository_graph
    from analyzer.graph.schema import GraphSchema
    from analyzer.ingestion.scanner import scan_repository
    from analyzer.parsers import parse_python
    from analyzer.extraction import extract_python

    repo_id = "e2e_test_every_file_node"
    client = _get_neo4j_client()
    try:
        client.connect()
        GraphSchema(client).apply()
        retriever = _get_retriever_for_neo4j(client)

        # Scan and parse only Python files from sample_repo
        repo_path = SAMPLE_REPO_PATH
        repo_files = []
        for fname in FIXTURE_FILES:
            fpath = os.path.join(repo_path, fname)
            if not os.path.exists(fpath):
                continue
            try:
                src = open(fpath, "rb").read()
                pr = parse_python(src)
                sha = fname  # stable pseudo-id for test
                rf = extract_python(pr, file_path=fpath, file_id=sha)
                repo_files.append(rf)
            except Exception:
                pass

        assert len(repo_files) > 0, "No fixture files were parsed"

        build_repository_graph(
            repository_files=repo_files,
            repository_name="sample_repo",
            client=client,
            repository_id=repo_id,
        )

        entities = retriever.list_all_entities(repo_id)
        assert len(entities) >= len(repo_files), (
            f"Expected >= {len(repo_files)} entities, got {len(entities)}"
        )
    finally:
        _cleanup_neo4j(client, repo_id)
        client.close()


# ---------------------------------------------------------------------------
# 3. Neo4j indexing is idempotent  (neo4j_only)
# ---------------------------------------------------------------------------


@neo4j_only
def test_neo4j_indexing_is_idempotent():
    """Running build_repository_graph twice produces the same node count.

    Property: MERGE semantics ensure no duplicate nodes are created.

    Validates: Requirements 3.3
    """
    from analyzer.graph.builder import build_repository_graph
    from analyzer.graph.schema import GraphSchema
    from analyzer.ingestion.scanner import scan_repository
    from analyzer.parsers import parse_python
    from analyzer.extraction import extract_python

    repo_id = "e2e_test_idempotent"
    client = _get_neo4j_client()
    try:
        client.connect()
        GraphSchema(client).apply()
        retriever = _get_retriever_for_neo4j(client)

        # Build repo_files from fixture
        repo_files = []
        for fname in FIXTURE_FILES:
            fpath = os.path.join(SAMPLE_REPO_PATH, fname)
            if not os.path.exists(fpath):
                continue
            try:
                src = open(fpath, "rb").read()
                pr = parse_python(src)
                rf = extract_python(pr, file_path=fpath, file_id=fname)
                repo_files.append(rf)
            except Exception:
                pass

        assert len(repo_files) > 0

        # Run 1
        build_repository_graph(
            repository_files=repo_files,
            repository_name="sample_repo",
            client=client,
            repository_id=repo_id,
        )
        count_1 = len(retriever.list_all_entities(repo_id))

        # Run 2 — should produce exactly the same count
        build_repository_graph(
            repository_files=repo_files,
            repository_name="sample_repo",
            client=client,
            repository_id=repo_id,
        )
        count_2 = len(retriever.list_all_entities(repo_id))

        assert count_2 == count_1, (
            f"Idempotency failed: first run={count_1}, second run={count_2}"
        )
    finally:
        _cleanup_neo4j(client, repo_id)
        client.close()


# ---------------------------------------------------------------------------
# 4. graph_nodes_created > 0 for non-empty repo  (neo4j_only)
# ---------------------------------------------------------------------------


@neo4j_only
def test_graph_nodes_created_gt_zero_for_nonempty_repo():
    """graph_nodes_created > 0 when the sample repo has parseable Python files.

    Uses the FastAPI TestClient with a real Neo4j but mocked Qdrant/embedder.

    Validates: Requirements 2.1, 2.2, 2.8
    """
    from analyzer.graph.neo4j_client import Neo4jClient
    from analyzer.retrieval.graph_retriever import GraphRetriever

    repo_id = "e2e_test_nodes_gt_zero"
    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_pwd = os.environ.get("NEO4J_PASSWORD", "neo4j")

    # Real Neo4j client wired into the app via dependency override
    neo4j_client = Neo4jClient(uri=neo4j_uri, username=neo4j_user, password=neo4j_pwd)
    neo4j_client.connect()

    real_retriever = GraphRetriever(neo4j_client)

    mock_pipeline = MagicMock()
    mock_pipeline.run.return_value = IndexingStats(
        repository_id=repo_id,
        files_processed=0,
        chunks_created=0,
        chunks_indexed=0,
        embedding_batches=0,
        status="completed",
        errors=[],
    )

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
        app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
        app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_PATH},
        )

        assert response.status_code == 200, response.text
        stats = response.json()["statistics"]
        assert stats["graph_nodes_created"] > 0, (
            f"Expected graph_nodes_created > 0, got {stats['graph_nodes_created']}"
        )
    finally:
        _clear_overrides()
        _cleanup_neo4j(neo4j_client, repo_id)
        neo4j_client.close()


# ---------------------------------------------------------------------------
# 5. Full indexing round-trip with sample_repo  (full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_full_indexing_roundtrip_sample_repo():
    """Full round-trip: index sample_repo → assert Qdrant chunks + Neo4j File nodes + Class node.

    Validates: Requirements 2.1, 2.2, 2.3, 2.8, 2.9, 3.2
    """
    from analyzer.graph.neo4j_client import Neo4jClient
    from analyzer.retrieval.graph_retriever import GraphRetriever
    from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig
    from analyzer.pipeline.indexing_pipeline import IndexingPipeline

    repo_id = "e2e_test_full_roundtrip"
    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_pwd = os.environ.get("NEO4J_PASSWORD", "neo4j")
    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    api_key = os.environ.get("EMBEDDING_API_KEY")
    model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))

    neo4j_client = Neo4jClient(uri=neo4j_uri, username=neo4j_user, password=neo4j_pwd)
    neo4j_client.connect()

    real_retriever = GraphRetriever(neo4j_client)
    qdrant_cfg = QdrantConfig(url=qdrant_url, collection_name=_TEST_COLLECTION, vector_size=dim)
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

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_PATH},
        )

        assert response.status_code == 200, response.text
        stats = response.json()["statistics"]

        # Qdrant: at least some chunks were indexed
        assert stats["chunks_indexed"] >= 1, "No chunks indexed into Qdrant"

        # Neo4j: at least one File node per fixture file
        files = real_retriever.get_files_in_repository(repo_id)
        file_names = [Path(f.file_path).name for f in files]
        for fname in FIXTURE_FILES:
            assert fname in file_names, f"Missing File node for {fname}"

        # Neo4j: at least one Class node (models.py defines BaseModel / UserModel)
        entities = real_retriever.list_all_entities(repo_id)
        class_entities = [e for e in entities if e.label == "Class"]
        assert len(class_entities) >= 1, "No Class nodes found after indexing models.py"

    finally:
        _clear_overrides()
        _cleanup_neo4j(neo4j_client, repo_id)
        # Clean up Qdrant test collection
        try:
            real_qdrant._get_client().delete_collection(_TEST_COLLECTION)
        except Exception:
            pass
        neo4j_client.close()


# ---------------------------------------------------------------------------
# 6. Semantic search returns results  (full_stack)
# ---------------------------------------------------------------------------


@full_stack
def test_semantic_search_returns_results():
    """After indexing, GET /search/semantic?q=calculate returns non-empty items.

    Validates: Requirements 2.3, 3.9
    """
    from analyzer.graph.neo4j_client import Neo4jClient
    from analyzer.retrieval.graph_retriever import GraphRetriever
    from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig
    from analyzer.pipeline.indexing_pipeline import IndexingPipeline

    repo_id = "e2e_test_semantic_search"
    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_pwd = os.environ.get("NEO4J_PASSWORD", "neo4j")
    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    api_key = os.environ.get("EMBEDDING_API_KEY")
    model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))

    collection = f"{_TEST_COLLECTION}_semantic"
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

        # Index the sample repo first
        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_PATH},
        )
        assert index_resp.status_code == 200, index_resp.text

        # Now do semantic search
        search_resp = tc.get("/search/semantic", params={"q": "calculate", "repository_id": repo_id})
        assert search_resp.status_code == 200, search_resp.text

        body = search_resp.json()
        assert "items" in body, f"Response missing 'items' key: {body}"
        assert len(body["items"]) > 0, "Semantic search returned no results for 'calculate'"

    finally:
        _clear_overrides()
        _cleanup_neo4j(neo4j_client, repo_id)
        try:
            real_qdrant._get_client().delete_collection(collection)
        except Exception:
            pass
        neo4j_client.close()


# ---------------------------------------------------------------------------
# 7. Entity list returns model class  (neo4j_only)
# ---------------------------------------------------------------------------


@neo4j_only
def test_entity_list_returns_model_class():
    """GET /graph/entities?repository_id=<id> returns BaseModel or UserModel.

    Validates: Requirements 2.4, 3.9
    """
    from analyzer.graph.neo4j_client import Neo4jClient
    from analyzer.retrieval.graph_retriever import GraphRetriever

    repo_id = "e2e_test_entity_list"
    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_pwd = os.environ.get("NEO4J_PASSWORD", "neo4j")

    neo4j_client = Neo4jClient(uri=neo4j_uri, username=neo4j_user, password=neo4j_pwd)
    neo4j_client.connect()
    real_retriever = GraphRetriever(neo4j_client)

    mock_pipeline = MagicMock()
    mock_pipeline.run.return_value = IndexingStats(
        repository_id=repo_id,
        files_processed=0,
        chunks_created=0,
        chunks_indexed=0,
        embedding_batches=0,
        status="completed",
        errors=[],
    )

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
        app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
        app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline

        tc = TestClient(app, raise_server_exceptions=False)

        # Index first so entities exist
        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_PATH},
        )
        assert index_resp.status_code == 200, index_resp.text

        # Fetch entity list
        list_resp = tc.get("/graph/entities", params={"repository_id": repo_id})
        assert list_resp.status_code == 200, list_resp.text

        body = list_resp.json()
        assert "items" in body, f"Response missing 'items' key: {body}"
        assert len(body["items"]) > 0, "Entity list is empty after indexing"

        names = {item["name"] for item in body["items"]}
        assert "BaseModel" in names or "UserModel" in names, (
            f"Neither BaseModel nor UserModel found in entity names: {names}"
        )

    finally:
        _clear_overrides()
        _cleanup_neo4j(neo4j_client, repo_id)
        neo4j_client.close()


# ---------------------------------------------------------------------------
# 8. Reindex idempotency  (neo4j_only)
# ---------------------------------------------------------------------------


@neo4j_only
def test_reindex_idempotency():
    """POST /repositories/{id}/reindex twice yields same graph_nodes_created.

    Validates: Requirements 3.3
    """
    from analyzer.graph.neo4j_client import Neo4jClient
    from analyzer.retrieval.graph_retriever import GraphRetriever

    repo_id = "e2e_test_reindex_idempotency"
    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_pwd = os.environ.get("NEO4J_PASSWORD", "neo4j")

    neo4j_client = Neo4jClient(uri=neo4j_uri, username=neo4j_user, password=neo4j_pwd)
    neo4j_client.connect()
    real_retriever = GraphRetriever(neo4j_client)

    mock_pipeline = MagicMock()
    mock_pipeline.run.return_value = IndexingStats(
        repository_id=repo_id,
        files_processed=0,
        chunks_created=0,
        chunks_indexed=0,
        embedding_batches=0,
        status="completed",
        errors=[],
    )

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
        app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
        app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline

        tc = TestClient(app, raise_server_exceptions=False)
        body = {"repository_path": SAMPLE_REPO_PATH}

        # First reindex
        resp1 = tc.post(f"/repositories/{repo_id}/reindex", json=body)
        assert resp1.status_code == 200, resp1.text
        nodes_1 = resp1.json()["statistics"]["graph_nodes_created"]

        # Reset mock pipeline return value (simulates fresh state)
        mock_pipeline.run.return_value = IndexingStats(
            repository_id=repo_id,
            files_processed=0,
            chunks_created=0,
            chunks_indexed=0,
            embedding_batches=0,
            status="completed",
            errors=[],
        )

        # Second reindex
        resp2 = tc.post(f"/repositories/{repo_id}/reindex", json=body)
        assert resp2.status_code == 200, resp2.text
        nodes_2 = resp2.json()["statistics"]["graph_nodes_created"]

        assert nodes_2 == nodes_1, (
            f"Reindex not idempotent: first={nodes_1}, second={nodes_2}"
        )

    finally:
        _clear_overrides()
        _cleanup_neo4j(neo4j_client, repo_id)
        neo4j_client.close()
