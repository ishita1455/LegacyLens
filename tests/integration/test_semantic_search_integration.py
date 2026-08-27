"""
Integration tests for the full semantic search pipeline:
  Qdrant + EmbeddingClient + HybridRetriever + FastAPI /search/semantic

Tests skip automatically when Qdrant or the embedding API is unavailable.

Setup::

    docker compose up -d qdrant
    export EMBEDDING_API_KEY=sk-...
    export QDRANT_URL=http://localhost:6333
    python -m pytest tests/integration/test_semantic_search_integration.py -v
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.chunking.chunker import CodeChunker
from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig, EmbeddingError
from analyzer.models.code_intelligence import (
    CodeClass,
    CodeFunction,
    EntityType,
    RepositoryFile,
    SourceLocation,
)
from analyzer.retrieval.graph_retriever import CodeContext, GraphRetriever
from analyzer.retrieval.hybrid_retriever import HybridRetriever
from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore


# ---------------------------------------------------------------------------
# Skip markers
# ---------------------------------------------------------------------------


def _qdrant_available() -> bool:
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    try:
        from analyzer.vectorstore.qdrant_store import QdrantStore, QdrantConfig
        s = QdrantStore(QdrantConfig(url=url, vector_size=3))
        return s.health_check()
    except Exception:
        return False


def _embedding_configured() -> bool:
    return bool(os.environ.get("EMBEDDING_API_KEY", "").strip())


qdrant_available = pytest.mark.skipif(
    not _qdrant_available(),
    reason="Qdrant not reachable",
)

embedding_configured = pytest.mark.skipif(
    not _embedding_configured(),
    reason="EMBEDDING_API_KEY not set",
)

both_available = pytest.mark.skipif(
    not (_qdrant_available() and _embedding_configured()),
    reason="Qdrant not reachable or EMBEDDING_API_KEY not set",
)

_TEST_COLLECTION = "legacylens_semantic_integration_test"
_DIM = 1536


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _loc(s=0, e=5):
    return SourceLocation(start_line=s, end_line=e)


def _make_function(fp, name, parent=None, return_type=None):
    fid = hashlib.sha256(f"{fp}::{parent + '.' if parent else ''}{name}".encode()).hexdigest()[:16]
    return CodeFunction(
        id=fid,
        entity_type=EntityType.METHOD if parent else EntityType.FUNCTION,
        name=name, file_path=fp, location=_loc(),
        parent_class=parent, return_type=return_type,
    )


def _make_rf(fp, language="python", classes=None, functions=None):
    return RepositoryFile(
        id=hashlib.md5(fp.encode()).hexdigest(),
        file_path=fp, language=language,
        classes=classes or [], functions=functions or [],
    )


# ---------------------------------------------------------------------------
# Qdrant-only integration (uses tiny mock vectors, no real embeddings)
# ---------------------------------------------------------------------------


@pytest.fixture()
def qdrant_store():
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    cfg = QdrantConfig(url=url, collection_name=_TEST_COLLECTION, vector_size=_DIM)
    store = QdrantStore(cfg)
    store.ensure_collection()
    yield store
    try:
        store._get_client().delete_collection(_TEST_COLLECTION)
    except Exception:
        pass


@qdrant_available
def test_chunk_index_and_retrieve(qdrant_store):
    """Chunk CIM objects, upsert mock vectors, search, verify entity IDs match."""
    calc = _make_function("/repo/utils.py", "calculate", return_type="int")
    rf = _make_rf("/repo/utils.py", functions=[calc])

    chunks = CodeChunker("repo1").chunk_file(rf)
    assert len(chunks) >= 1

    # Use a mock vector (real embeddings not needed for Qdrant round-trip test)
    mock_vector = [0.1] * _DIM
    for chunk in chunks:
        qdrant_store.upsert(chunk.chunk_id, mock_vector, chunk.to_payload())

    results = qdrant_store.search(mock_vector, limit=5)
    entity_ids = {r.entity_id for r in results}
    assert calc.id in entity_ids


@qdrant_available
def test_delete_repository_clears_chunks(qdrant_store):
    """Deleting by repository_id removes all its chunks."""
    fn = _make_function("/repo/x.py", "foo")
    rf = _make_rf("/repo/x.py", functions=[fn])
    chunks = CodeChunker("repo_to_delete").chunk_file(rf)
    mock_vector = [0.5] * _DIM
    for chunk in chunks:
        qdrant_store.upsert(chunk.chunk_id, mock_vector, chunk.to_payload())

    qdrant_store.delete_by_repository("repo_to_delete")
    results = qdrant_store.search(mock_vector, limit=10, repository_id="repo_to_delete")
    assert results == []


# ---------------------------------------------------------------------------
# Full pipeline (Qdrant + real embeddings)
# ---------------------------------------------------------------------------


@both_available
def test_full_pipeline_embed_index_search():
    """
    End-to-end: chunk → embed → upsert → search → verify result entity_id.
    Requires EMBEDDING_API_KEY and a running Qdrant instance.
    """
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    api_key = os.environ.get("EMBEDDING_API_KEY")
    model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")

    cfg_q = QdrantConfig(url=url, collection_name=_TEST_COLLECTION, vector_size=_DIM)
    store = QdrantStore(cfg_q)
    store.ensure_collection()

    try:
        cfg_e = EmbeddingConfig(api_key=api_key, model=model, dimension=_DIM)
        embedder = EmbeddingClient(cfg_e)

        calc = _make_function("/repo/utils.py", "calculate_tax", return_type="float")
        rf = _make_rf("/repo/utils.py", functions=[calc])
        chunks = CodeChunker("repo_e2e").chunk_file(rf)

        # Embed and upsert
        for chunk in chunks:
            vec = embedder.embed(chunk.content)
            store.upsert(chunk.chunk_id, vec, chunk.to_payload())

        # Search with a semantically similar phrase
        query_vec = embedder.embed("tax calculation function")
        results = store.search(query_vec, limit=5)
        entity_ids = {r.entity_id for r in results}
        assert calc.id in entity_ids
    finally:
        try:
            store._get_client().delete_collection(_TEST_COLLECTION)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# FastAPI /search/semantic with mocked hybrid retriever
# ---------------------------------------------------------------------------


def test_semantic_api_endpoint_with_mock():
    """
    The /search/semantic endpoint returns 200 with correct structure when
    HybridRetriever is mocked (no Qdrant or API key needed).
    """
    from backend.dependencies import get_graph_retriever, get_hybrid_retriever, get_neo4j_client
    from backend.main import app
    from analyzer.retrieval.hybrid_retriever import HybridSearchResult

    mock_hybrid = MagicMock(spec=HybridRetriever)
    mock_hybrid.search.return_value = [
        HybridSearchResult(
            entity_id="e1",
            entity_name="calculate_tax",
            file_path="/repo/utils.py",
            entity_type="function",
            language="python",
            score=0.92,
        )
    ]

    app.dependency_overrides[get_hybrid_retriever] = lambda: mock_hybrid
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()

    try:
        c = TestClient(app)
        r = c.get("/search/semantic?q=tax+calculation")
        assert r.status_code == 200
        data = r.json()
        assert data["count"] == 1
        assert data["items"][0]["entity_name"] == "calculate_tax"
        assert data["items"][0]["score"] == pytest.approx(0.92, abs=0.01)
    finally:
        app.dependency_overrides.clear()


def test_semantic_api_503_on_embedding_error():
    """When EmbeddingError is raised, the endpoint returns 503."""
    from backend.dependencies import get_graph_retriever, get_hybrid_retriever, get_neo4j_client
    from backend.main import app
    from analyzer.embeddings.client import EmbeddingError
    from analyzer.retrieval.hybrid_retriever import HybridRetriever

    mock_hybrid = MagicMock(spec=HybridRetriever)
    mock_hybrid.search.side_effect = EmbeddingError("API key invalid")

    app.dependency_overrides[get_hybrid_retriever] = lambda: mock_hybrid
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()

    try:
        c = TestClient(app)
        r = c.get("/search/semantic?q=test")
        assert r.status_code == 503
    finally:
        app.dependency_overrides.clear()
