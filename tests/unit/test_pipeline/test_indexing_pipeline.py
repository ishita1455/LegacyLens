"""
Unit tests for analyzer/pipeline/indexing_pipeline.py.
All external services (EmbeddingClient, QdrantStore, CodeChunker) are mocked.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.pipeline.indexing_pipeline import IndexingPipeline, IndexingStats
from analyzer.embeddings.client import EmbeddingError
from analyzer.vectorstore.qdrant_store import QdrantError
from analyzer.models.code_intelligence import (
    CodeFunction,
    RepositoryFile,
    EntityType,
    SourceLocation,
)
from analyzer.chunking.chunker import CodeChunk


# ---------------------------------------------------------------------------
# CIM helpers
# ---------------------------------------------------------------------------


def _loc():
    return SourceLocation(start_line=0, end_line=5)


def _make_id(fp, q):
    return hashlib.sha256(f"{fp}::{q}".encode()).hexdigest()[:16]


def _fn(fp, name):
    fid = _make_id(fp, name)
    return CodeFunction(
        id=fid,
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


def _chunk(
    chunk_id="cid1",
    entity_id="eid1",
    content="Function: calc",
    repository_id="repo1",
):
    return CodeChunk(
        chunk_id=chunk_id,
        entity_id=entity_id,
        repository_id=repository_id,
        file_id="fid1",
        file_path="/f.py",
        language="python",
        entity_type="function",
        entity_name="calc",
        content=content,
    )


# ---------------------------------------------------------------------------
# Mock factories
# ---------------------------------------------------------------------------


def _make_pipeline(chunks=None, embed_return=None, batch_size=100):
    """Return (pipeline, qdrant_mock, embedder_mock, chunker_mock)."""
    qdrant = MagicMock()
    embedder = MagicMock()
    chunker = MagicMock()

    if chunks is None:
        chunks = [_chunk()]
    chunker.chunk_files.return_value = chunks

    if embed_return is None:
        embed_return = [[0.1] * 3 for _ in chunks]
    embedder.embed_batch.return_value = embed_return

    config_mock = MagicMock()
    config_mock.batch_size = batch_size
    embedder._config = config_mock

    pipeline = IndexingPipeline(
        qdrant_store=qdrant,
        embedding_client=embedder,
        chunker=chunker,
    )
    return pipeline, qdrant, embedder, chunker


# ---------------------------------------------------------------------------
# Tests — successful path
# ---------------------------------------------------------------------------


class TestSuccessfulIndexing:
    def test_returns_indexing_stats(self):
        pipeline, _, _, _ = _make_pipeline()
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert isinstance(stats, IndexingStats)

    def test_status_completed_on_success(self):
        pipeline, _, _, _ = _make_pipeline()
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.status == "completed"

    def test_repository_id_in_stats(self):
        pipeline, _, _, _ = _make_pipeline()
        stats = pipeline.run("my_repo", [_rf("/f.py")])
        assert stats.repository_id == "my_repo"

    def test_files_processed_count(self):
        pipeline, _, _, _ = _make_pipeline()
        files = [_rf("/a.py"), _rf("/b.py")]
        stats = pipeline.run("repo1", files)
        assert stats.files_processed == 2

    def test_chunks_created_count(self):
        chunks = [_chunk("c1"), _chunk("c2"), _chunk("c3")]
        pipeline, qdrant, embedder, _ = _make_pipeline(chunks=chunks)
        embedder.embed_batch.return_value = [[0.1, 0.2, 0.3]] * 3
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.chunks_created == 3

    def test_chunks_indexed_count(self):
        chunks = [_chunk("c1"), _chunk("c2")]
        pipeline, qdrant, embedder, _ = _make_pipeline(chunks=chunks)
        embedder.embed_batch.return_value = [[0.1]] * 2
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.chunks_indexed == 2

    def test_no_errors_on_success(self):
        pipeline, _, _, _ = _make_pipeline()
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.errors == []

    def test_embedding_batches_count(self):
        pipeline, _, _, _ = _make_pipeline()
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.embedding_batches == 1


# ---------------------------------------------------------------------------
# Tests — idempotency (delete before upsert)
# ---------------------------------------------------------------------------


class TestIdempotency:
    def test_delete_called_before_upsert(self):
        pipeline, qdrant, _, _ = _make_pipeline()
        pipeline.run("repo1", [_rf("/f.py")])

        call_names = [c[0] for c in qdrant.method_calls]
        assert "delete_by_repository" in call_names
        assert "upsert_batch" in call_names

        delete_idx = next(
            i for i, (n, _, _) in enumerate(qdrant.method_calls)
            if n == "delete_by_repository"
        )
        upsert_idx = next(
            i for i, (n, _, _) in enumerate(qdrant.method_calls)
            if n == "upsert_batch"
        )
        assert delete_idx < upsert_idx

    def test_delete_called_with_repository_id(self):
        pipeline, qdrant, _, _ = _make_pipeline()
        pipeline.run("target_repo", [_rf("/f.py")])
        qdrant.delete_by_repository.assert_called_once_with("target_repo")

    def test_ensure_collection_called(self):
        pipeline, qdrant, _, _ = _make_pipeline()
        pipeline.run("repo1", [_rf("/f.py")])
        qdrant.ensure_collection.assert_called_once()


# ---------------------------------------------------------------------------
# Tests — empty repository
# ---------------------------------------------------------------------------


class TestEmptyRepository:
    def test_empty_file_list_returns_stats(self):
        pipeline, qdrant, embedder, chunker = _make_pipeline(chunks=[])
        stats = pipeline.run("repo1", [])
        assert stats.chunks_created == 0
        assert stats.chunks_indexed == 0

    def test_empty_repo_status_completed(self):
        pipeline, _, _, chunker = _make_pipeline(chunks=[])
        stats = pipeline.run("repo1", [])
        assert stats.status == "completed"

    def test_empty_repo_no_embedding_calls(self):
        pipeline, _, embedder, chunker = _make_pipeline(chunks=[])
        pipeline.run("repo1", [])
        embedder.embed_batch.assert_not_called()

    def test_empty_repo_no_upsert_calls(self):
        pipeline, qdrant, _, chunker = _make_pipeline(chunks=[])
        pipeline.run("repo1", [])
        qdrant.upsert_batch.assert_not_called()


# ---------------------------------------------------------------------------
# Tests — batch splitting
# ---------------------------------------------------------------------------


class TestBatchSplitting:
    def test_multiple_batches_when_chunks_exceed_batch_size(self):
        chunks = [_chunk(f"c{i}", f"e{i}", f"content {i}") for i in range(5)]
        vectors_per_call = [[0.1, 0.2, 0.3]] * 5

        pipeline, qdrant, embedder, _ = _make_pipeline(chunks=chunks, batch_size=2)
        embedder.embed_batch.side_effect = [
            vectors_per_call[:2],
            vectors_per_call[2:4],
            vectors_per_call[4:],
        ]
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.embedding_batches == 3
        assert embedder.embed_batch.call_count == 3

    def test_single_batch_when_chunks_within_size(self):
        chunks = [_chunk(f"c{i}") for i in range(3)]
        pipeline, _, embedder, _ = _make_pipeline(chunks=chunks, batch_size=10)
        embedder.embed_batch.return_value = [[0.1]] * 3
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.embedding_batches == 1
        assert embedder.embed_batch.call_count == 1


# ---------------------------------------------------------------------------
# Tests — embedding failure
# ---------------------------------------------------------------------------


class TestEmbeddingFailure:
    def test_embedding_error_recorded_in_stats(self):
        pipeline, _, embedder, _ = _make_pipeline()
        embedder.embed_batch.side_effect = EmbeddingError("API down")
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert len(stats.errors) >= 1
        assert any("API down" in e for e in stats.errors)

    def test_status_failed_when_all_batches_fail(self):
        pipeline, _, embedder, _ = _make_pipeline()
        embedder.embed_batch.side_effect = EmbeddingError("API down")
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.status == "failed"
        assert stats.chunks_indexed == 0

    def test_partial_status_when_some_batches_succeed(self):
        chunks = [_chunk(f"c{i}", f"e{i}", f"content {i}") for i in range(4)]
        pipeline, qdrant, embedder, _ = _make_pipeline(chunks=chunks, batch_size=2)
        embedder.embed_batch.side_effect = [
            [[0.1, 0.2]] * 2,        # first batch succeeds
            EmbeddingError("API down"),  # second batch fails
        ]
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.status == "partial"
        assert stats.chunks_indexed == 2
        assert len(stats.errors) >= 1


# ---------------------------------------------------------------------------
# Tests — Qdrant failure
# ---------------------------------------------------------------------------


class TestQdrantFailure:
    def test_qdrant_upsert_error_recorded(self):
        pipeline, qdrant, _, _ = _make_pipeline()
        qdrant.upsert_batch.side_effect = QdrantError("connection refused")
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert len(stats.errors) >= 1

    def test_ensure_collection_failure_returns_failed(self):
        pipeline, qdrant, _, _ = _make_pipeline()
        qdrant.ensure_collection.side_effect = QdrantError("cannot connect")
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.status == "failed"
        assert stats.chunks_indexed == 0

    def test_delete_failure_returns_failed(self):
        pipeline, qdrant, _, _ = _make_pipeline()
        qdrant.delete_by_repository.side_effect = QdrantError("delete failed")
        stats = pipeline.run("repo1", [_rf("/f.py")])
        assert stats.status == "failed"


# ---------------------------------------------------------------------------
# Tests — payload / metadata preservation
# ---------------------------------------------------------------------------


class TestPayloadMetadata:
    def test_upsert_called_with_chunk_ids(self):
        chunk = _chunk(chunk_id="my_chunk_id", entity_id="entity_123")
        pipeline, qdrant, embedder, _ = _make_pipeline(chunks=[chunk])
        embedder.embed_batch.return_value = [[0.5, 0.6, 0.7]]
        pipeline.run("repo1", [_rf("/f.py")])
        call_args = qdrant.upsert_batch.call_args
        assert call_args[0][0] == ["my_chunk_id"]

    def test_upsert_called_with_vectors(self):
        chunk = _chunk()
        vector = [0.1, 0.2, 0.3]
        pipeline, qdrant, embedder, _ = _make_pipeline(chunks=[chunk])
        embedder.embed_batch.return_value = [vector]
        pipeline.run("repo1", [_rf("/f.py")])
        call_args = qdrant.upsert_batch.call_args
        assert call_args[0][1] == [vector]

    def test_chunker_receives_repo_files(self):
        pipeline, _, _, chunker = _make_pipeline()
        files = [_rf("/a.py"), _rf("/b.py")]
        pipeline.run("repo1", files)
        chunker.chunk_files.assert_called_once_with(files)
