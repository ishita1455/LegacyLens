"""
Unit tests for analyzer/vectorstore/qdrant_store.py.

Qdrant is fully mocked — no running instance required.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.vectorstore.qdrant_store import (
    QdrantConfig,
    QdrantError,
    QdrantStore,
    VectorSearchResult,
    _str_to_uuid,
)


# ---------------------------------------------------------------------------
# _str_to_uuid helper
# ---------------------------------------------------------------------------

class TestStrToUuid:
    def test_returns_valid_uuid(self):
        result = _str_to_uuid("my_chunk_id")
        uuid.UUID(result)  # raises if invalid

    def test_deterministic(self):
        assert _str_to_uuid("abc") == _str_to_uuid("abc")

    def test_different_inputs_different_uuids(self):
        assert _str_to_uuid("a") != _str_to_uuid("b")

    def test_returns_string(self):
        assert isinstance(_str_to_uuid("test"), str)


# ---------------------------------------------------------------------------
# QdrantConfig
# ---------------------------------------------------------------------------

class TestQdrantConfig:
    def test_from_env_reads_url(self, monkeypatch):
        monkeypatch.setenv("QDRANT_URL", "http://myhost:6333")
        monkeypatch.setenv("QDRANT_COLLECTION", "my_col")
        cfg = QdrantConfig.from_env()
        assert cfg.url == "http://myhost:6333"
        assert cfg.collection_name == "my_col"

    def test_from_env_defaults(self, monkeypatch):
        monkeypatch.delenv("QDRANT_URL", raising=False)
        monkeypatch.delenv("QDRANT_COLLECTION", raising=False)
        cfg = QdrantConfig.from_env()
        assert cfg.url == "http://localhost:6333"
        assert cfg.collection_name == "legacylens_code"

    def test_from_env_api_key_none_when_empty(self, monkeypatch):
        monkeypatch.setenv("QDRANT_API_KEY", "")
        cfg = QdrantConfig.from_env()
        assert cfg.api_key is None

    def test_from_env_api_key_set(self, monkeypatch):
        monkeypatch.setenv("QDRANT_API_KEY", "my-key")
        cfg = QdrantConfig.from_env()
        assert cfg.api_key == "my-key"

    def test_from_env_vector_size(self, monkeypatch):
        monkeypatch.setenv("EMBEDDING_DIMENSION", "512")
        cfg = QdrantConfig.from_env()
        assert cfg.vector_size == 512


# ---------------------------------------------------------------------------
# Shared mock factory
# ---------------------------------------------------------------------------

def _make_store(collection="test_col", url="http://localhost:6333"):
    cfg = QdrantConfig(url=url, collection_name=collection, vector_size=3)
    store = QdrantStore(cfg)
    mock_client = MagicMock()
    store._client = mock_client
    return store, mock_client


# ---------------------------------------------------------------------------
# QdrantStore.ensure_collection
# ---------------------------------------------------------------------------

class TestEnsureCollection:
    def test_creates_collection_when_missing(self):
        store, mc = _make_store("my_col")
        mc.get_collections.return_value.collections = []

        with patch("qdrant_client.QdrantClient", return_value=mc):
            with patch("analyzer.vectorstore.qdrant_store.VectorParams") as VP:
                with patch("analyzer.vectorstore.qdrant_store.Distance") as D:
                    store.ensure_collection()

        mc.create_collection.assert_called_once()
        call_kwargs = mc.create_collection.call_args[1]
        assert call_kwargs["collection_name"] == "my_col"

    def test_skips_creation_when_exists(self):
        store, mc = _make_store("existing")
        existing_col = MagicMock()
        existing_col.name = "existing"
        mc.get_collections.return_value.collections = [existing_col]

        store.ensure_collection()
        mc.create_collection.assert_not_called()

    def test_raises_qdrant_error_when_package_missing(self):
        cfg = QdrantConfig(url="http://localhost:6333")
        store = QdrantStore(cfg)
        with patch.dict("sys.modules", {"qdrant_client": None, "qdrant_client.models": None}):
            with pytest.raises((QdrantError, ImportError)):
                store.ensure_collection()


# ---------------------------------------------------------------------------
# QdrantStore.upsert
# ---------------------------------------------------------------------------

class TestUpsert:
    def test_upsert_calls_client_upsert(self):
        store, mc = _make_store()
        store.upsert("chunk1", [0.1, 0.2, 0.3], {"entity_id": "e1"})
        mc.upsert.assert_called_once()

    def test_upsert_passes_collection_name(self):
        store, mc = _make_store("my_collection")
        store.upsert("chunk1", [0.1], {"entity_id": "e1"})
        kwargs = mc.upsert.call_args[1]
        assert kwargs["collection_name"] == "my_collection"

    def test_upsert_chunk_id_in_payload(self):
        store, mc = _make_store()
        store.upsert("my_chunk", [0.1], {"entity_id": "e1"})
        points = mc.upsert.call_args[1]["points"]
        assert any(p.payload.get("chunk_id") == "my_chunk" for p in points)


# ---------------------------------------------------------------------------
# QdrantStore.upsert_batch
# ---------------------------------------------------------------------------

class TestUpsertBatch:
    def test_batch_empty_is_noop(self):
        store, mc = _make_store()
        store.upsert_batch([], [], [])
        mc.upsert.assert_not_called()

    def test_batch_mismatched_lengths_raises(self):
        store, mc = _make_store()
        with pytest.raises(ValueError, match="same length"):
            store.upsert_batch(["a", "b"], [[0.1]], [{}])

    def test_batch_calls_upsert_once(self):
        store, mc = _make_store()
        with patch("analyzer.vectorstore.qdrant_store.PointStruct", side_effect=lambda **kw: kw):
            store.upsert_batch(
                ["c1", "c2"],
                [[0.1, 0.2], [0.3, 0.4]],
                [{"entity_id": "e1"}, {"entity_id": "e2"}],
            )
        mc.upsert.assert_called_once()
        points = mc.upsert.call_args[1]["points"]
        assert len(points) == 2

    def test_batch_chunk_ids_in_payloads(self):
        store, mc = _make_store()
        captured = []

        def _cap(**kw):
            captured.extend(kw["points"])

        mc.upsert.side_effect = _cap
        with patch("analyzer.vectorstore.qdrant_store.PointStruct", side_effect=lambda **kw: kw):
            store.upsert_batch(["cA", "cB"], [[0.1], [0.2]], [{}, {}])

        ids = {p["payload"]["chunk_id"] for p in captured}
        assert ids == {"cA", "cB"}


# ---------------------------------------------------------------------------
# QdrantStore.search
# ---------------------------------------------------------------------------

class TestSearch:
    def _make_hit(self, chunk_id, entity_id, score, **extra):
        hit = MagicMock()
        hit.id = _str_to_uuid(chunk_id)
        hit.score = score
        hit.payload = {"chunk_id": chunk_id, "entity_id": entity_id, **extra}
        return hit

    def test_search_returns_vector_search_results(self):
        store, mc = _make_store()
        mc.search.return_value = [
            self._make_hit("c1", "e1", 0.9),
            self._make_hit("c2", "e2", 0.7),
        ]
        results = store.search([0.1, 0.2, 0.3])
        assert len(results) == 2
        assert all(isinstance(r, VectorSearchResult) for r in results)

    def test_search_scores_preserved(self):
        store, mc = _make_store()
        mc.search.return_value = [self._make_hit("c1", "e1", 0.85)]
        results = store.search([0.1])
        assert results[0].score == 0.85

    def test_search_entity_id_preserved(self):
        store, mc = _make_store()
        mc.search.return_value = [self._make_hit("c1", "entity_abc", 0.9)]
        results = store.search([0.1])
        assert results[0].entity_id == "entity_abc"

    def test_search_chunk_id_preserved(self):
        store, mc = _make_store()
        mc.search.return_value = [self._make_hit("my_chunk", "e1", 0.8)]
        results = store.search([0.1])
        assert results[0].chunk_id == "my_chunk"

    def test_search_limit_capped_at_50(self):
        store, mc = _make_store()
        mc.search.return_value = []
        store.search([0.1], limit=999)
        call_kwargs = mc.search.call_args[1]
        assert call_kwargs["limit"] <= 50

    def test_search_passes_collection_name(self):
        store, mc = _make_store("my_col")
        mc.search.return_value = []
        store.search([0.1])
        assert mc.search.call_args[1]["collection_name"] == "my_col"

    def test_search_with_repository_filter(self):
        store, mc = _make_store()
        mc.search.return_value = []
        with patch("analyzer.vectorstore.qdrant_store.Filter") as MockFilter:
            with patch("analyzer.vectorstore.qdrant_store.FieldCondition"):
                with patch("analyzer.vectorstore.qdrant_store.MatchValue"):
                    store.search([0.1], repository_id="repo1")
        # Filter should have been created
        MockFilter.assert_called_once()

    def test_search_no_filter_when_no_repo_id(self):
        store, mc = _make_store()
        mc.search.return_value = []
        store.search([0.1])
        call_kwargs = mc.search.call_args[1]
        assert call_kwargs.get("query_filter") is None

    def test_search_empty_results(self):
        store, mc = _make_store()
        mc.search.return_value = []
        results = store.search([0.1])
        assert results == []


# ---------------------------------------------------------------------------
# QdrantStore.delete_by_repository
# ---------------------------------------------------------------------------

class TestDeleteByRepository:
    def test_delete_calls_client_delete(self):
        store, mc = _make_store()
        with patch("analyzer.vectorstore.qdrant_store.Filter"):
            with patch("analyzer.vectorstore.qdrant_store.FieldCondition"):
                with patch("analyzer.vectorstore.qdrant_store.MatchValue"):
                    store.delete_by_repository("repo1")
        mc.delete.assert_called_once()

    def test_delete_passes_collection_name(self):
        store, mc = _make_store("col_x")
        with patch("analyzer.vectorstore.qdrant_store.Filter"):
            with patch("analyzer.vectorstore.qdrant_store.FieldCondition"):
                with patch("analyzer.vectorstore.qdrant_store.MatchValue"):
                    store.delete_by_repository("repo1")
        assert mc.delete.call_args[1]["collection_name"] == "col_x"


# ---------------------------------------------------------------------------
# QdrantStore.health_check
# ---------------------------------------------------------------------------

class TestHealthCheck:
    def test_health_ok_when_reachable(self):
        store, mc = _make_store()
        mc.get_collections.return_value = MagicMock()
        assert store.health_check() is True

    def test_health_false_on_exception(self):
        store, mc = _make_store()
        mc.get_collections.side_effect = Exception("refused")
        assert store.health_check() is False


# ---------------------------------------------------------------------------
# VectorSearchResult
# ---------------------------------------------------------------------------

class TestVectorSearchResult:
    def test_entity_name_from_payload(self):
        r = VectorSearchResult("c1", "e1", 0.9, {"entity_name": "bark"})
        assert r.entity_name == "bark"

    def test_file_path_from_payload(self):
        r = VectorSearchResult("c1", "e1", 0.9, {"file_path": "/f.py"})
        assert r.file_path == "/f.py"

    def test_entity_type_from_payload(self):
        r = VectorSearchResult("c1", "e1", 0.9, {"entity_type": "method"})
        assert r.entity_type == "method"

    def test_language_from_payload(self):
        r = VectorSearchResult("c1", "e1", 0.9, {"language": "python"})
        assert r.language == "python"

    def test_missing_fields_return_none(self):
        r = VectorSearchResult("c1", "e1", 0.9, {})
        assert r.entity_name is None
        assert r.file_path is None

    def test_score_preserved(self):
        r = VectorSearchResult("c1", "e1", 0.75)
        assert r.score == 0.75


# ---------------------------------------------------------------------------
# QdrantError
# ---------------------------------------------------------------------------

class TestQdrantError:
    def test_is_runtime_error(self):
        assert isinstance(QdrantError("msg"), RuntimeError)
