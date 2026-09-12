"""
Integration tests for the full indexing pipeline.
Auto-skip when Neo4j, Qdrant, or embedding API key is unavailable.
"""
from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.pipeline.indexing_pipeline import IndexingPipeline, IndexingStats
from analyzer.models.code_intelligence import (
    CodeFunction,
    EntityType,
    RepositoryFile,
    SourceLocation,
)
from analyzer.chunking.chunker import CodeChunker
from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore


# ---------------------------------------------------------------------------
# Skip helpers
# ---------------------------------------------------------------------------


def _qdrant_available():
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    try:
        s = QdrantStore(QdrantConfig(url=url, vector_size=3))
        return s.health_check()
    except Exception:
        return False


def _embedding_configured():
    return bool(os.environ.get("EMBEDDING_API_KEY", "").strip())


def _neo4j_available():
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


qdrant_only = pytest.mark.skipif(
    not _qdrant_available(),
    reason="Qdrant not reachable",
)

full_pipeline = pytest.mark.skipif(
    not (_qdrant_available() and _embedding_configured()),
    reason="Qdrant not reachable or EMBEDDING_API_KEY not set",
)


# ---------------------------------------------------------------------------
# CIM helpers
# ---------------------------------------------------------------------------


def _loc():
    return SourceLocation(start_line=0, end_line=5)


def _make_id(fp, q):
    return hashlib.sha256(f"{fp}::{q}".encode()).hexdigest()[:16]


def _fn(fp, name):
    return CodeFunction(
        id=_make_id(fp, name),
        entity_type=EntityType.FUNCTION,
        name=name,
        file_path=fp,
        location=_loc(),
    )


def _rf(fp, functions=None):
    return RepositoryFile(
        id=hashlib.md5(fp.encode()).hexdigest(),
        file_path=fp,
        language="python",
        classes=[],
        functions=functions or [],
    )


_TEST_COLLECTION = "legacylens_indexing_integration_test"
_DIM = 4


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@qdrant_only
def test_pipeline_with_mock_embedder():
    """Test the pipeline end-to-end with a mock embedder (no API key needed)."""
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    cfg = QdrantConfig(url=url, collection_name=_TEST_COLLECTION, vector_size=_DIM)
    store = QdrantStore(cfg)
    store.ensure_collection()

    try:
        mock_embedder = MagicMock()
        config_mock = MagicMock()
        config_mock.batch_size = 100
        mock_embedder._config = config_mock

        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunks = CodeChunker("repo_test").chunk_files([rf])
        mock_embedder.embed_batch.return_value = [[0.1] * _DIM for _ in chunks]

        pipeline = IndexingPipeline(
            qdrant_store=store,
            embedding_client=mock_embedder,
        )
        stats = pipeline.run("repo_test", [rf])

        assert stats.status == "completed"
        assert stats.chunks_indexed >= 1
        assert stats.errors == []
    finally:
        try:
            store._get_client().delete_collection(_TEST_COLLECTION)
        except Exception:
            pass


@qdrant_only
def test_pipeline_idempotent():
    """Running the pipeline twice produces the same final state."""
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    cfg = QdrantConfig(url=url, collection_name=_TEST_COLLECTION, vector_size=_DIM)
    store = QdrantStore(cfg)
    store.ensure_collection()

    try:
        mock_embedder = MagicMock()
        config_mock = MagicMock()
        config_mock.batch_size = 100
        mock_embedder._config = config_mock

        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunks = CodeChunker("repo_idempotent").chunk_files([rf])
        mock_embedder.embed_batch.return_value = [[0.5] * _DIM for _ in chunks]

        pipeline = IndexingPipeline(
            qdrant_store=store,
            embedding_client=mock_embedder,
        )

        # Run twice
        stats1 = pipeline.run("repo_idempotent", [rf])
        stats2 = pipeline.run("repo_idempotent", [rf])

        # Both runs should succeed with same chunk count
        assert stats1.chunks_indexed == stats2.chunks_indexed
        assert stats2.status == "completed"

        # Verify no duplicates in Qdrant
        results = store.search([0.5] * _DIM, limit=50, repository_id="repo_idempotent")
        chunk_ids = [r.chunk_id for r in results]
        assert len(chunk_ids) == len(set(chunk_ids)), "Duplicate chunks found!"
    finally:
        try:
            store._get_client().delete_collection(_TEST_COLLECTION)
        except Exception:
            pass


def test_pipeline_with_fully_mocked_services():
    """Pipeline works correctly with all services mocked (no external deps)."""
    from analyzer.chunking.chunker import CodeChunk

    qdrant_mock = MagicMock()
    embedder_mock = MagicMock()
    chunker_mock = MagicMock()
    config_mock = MagicMock()
    config_mock.batch_size = 100
    embedder_mock._config = config_mock

    chunk = CodeChunk(
        chunk_id="cid1",
        entity_id="eid1",
        repository_id="r1",
        file_id="fid1",
        file_path="/f.py",
        language="python",
        entity_type="function",
        entity_name="calc",
        content="Function: calc",
    )
    chunker_mock.chunk_files.return_value = [chunk]
    embedder_mock.embed_batch.return_value = [[0.1, 0.2, 0.3]]

    pipeline = IndexingPipeline(
        qdrant_store=qdrant_mock,
        embedding_client=embedder_mock,
        chunker=chunker_mock,
    )
    stats = pipeline.run("test_repo", [])

    assert stats.status == "completed"
    qdrant_mock.ensure_collection.assert_called_once()
    qdrant_mock.delete_by_repository.assert_called_once_with("test_repo")
    qdrant_mock.upsert_batch.assert_called_once()


@full_pipeline
def test_full_pipeline_with_real_embeddings():
    """Full end-to-end test with real Qdrant and real embedding API."""
    from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig

    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    api_key = os.environ.get("EMBEDDING_API_KEY")
    model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")

    cfg_q = QdrantConfig(url=url, collection_name=_TEST_COLLECTION, vector_size=1536)
    store = QdrantStore(cfg_q)
    store.ensure_collection()

    try:
        cfg_e = EmbeddingConfig(api_key=api_key, model=model, dimension=1536)
        embedder = EmbeddingClient(cfg_e)

        fn = _fn("/repo/utils.py", "calculate_total")
        rf = _rf("/repo/utils.py", functions=[fn])

        pipeline = IndexingPipeline(qdrant_store=store, embedding_client=embedder)
        stats = pipeline.run("integration_test_repo", [rf])

        assert stats.status in ("completed", "partial")
        assert stats.chunks_indexed >= 1
    finally:
        try:
            store._get_client().delete_collection(_TEST_COLLECTION)
        except Exception:
            pass
