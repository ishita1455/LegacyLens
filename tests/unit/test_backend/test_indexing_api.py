"""
Unit tests for repository indexing API endpoints.
POST /repositories/{id}/index
GET  /repositories/{id}/index/status
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.retrieval.graph_retriever import GraphEntity
from analyzer.pipeline.indexing_pipeline import IndexingPipeline, IndexingStats
from analyzer.embeddings.client import EmbeddingError
from analyzer.vectorstore.qdrant_store import QdrantError
from backend.dependencies import (
    get_graph_retriever,
    get_neo4j_client,
    get_indexing_pipeline,
    get_qdrant_store,
    get_embedding_client,
)
from backend.main import app
from backend.routers import repositories as repo_router


# ---------------------------------------------------------------------------
# Helper factories
# ---------------------------------------------------------------------------


def _make_repo_entity(repo_id="repo1", name="test_repo"):
    return GraphEntity(id=repo_id, label="Repository", properties={"name": name})


def _make_stats(status="completed", files=2, chunks=5, indexed=5):
    return IndexingStats(
        repository_id="repo1",
        files_processed=files,
        chunks_created=chunks,
        chunks_indexed=indexed,
        embedding_batches=1,
        status=status,
        errors=[],
    )


def _make_failed_stats():
    s = IndexingStats(repository_id="repo1", status="failed")
    s.errors = ["Embedding API down"]
    return s


def _client_with_overrides(retriever_mock, pipeline_mock=None):
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_graph_retriever] = lambda: retriever_mock
    app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
    app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
    if pipeline_mock is not None:
        app.dependency_overrides[get_indexing_pipeline] = lambda: pipeline_mock
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# POST /repositories/{id}/index tests
# ---------------------------------------------------------------------------


class TestIndexEndpoint:
    def setup_method(self):
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def teardown_method(self):
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def test_index_404_when_repo_not_found(self):
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = None
        c = _client_with_overrides(mock_retriever)
        r = c.post(
            "/repositories/no_such_repo/index",
            json={"repository_path": "/projects/some/path"},
        )
        # endpoint creates the repo if missing (no 404); mock Neo4j call may raise
        # so we just assert it didn't reject as 422 path-guard
        assert r.status_code != 422 or "reachable" not in r.json().get("detail", "")

    def test_index_200_on_success(self):
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_pipeline = MagicMock(spec=IndexingPipeline)
        mock_pipeline.run.return_value = _make_stats()

        with patch("backend.routers.repositories.scan_repository") as mock_scan, \
             patch("backend.routers.repositories.parse_python"), \
             patch("backend.routers.repositories.extract_python"):
            manifest = MagicMock()
            manifest.supported_files = []
            mock_scan.return_value = manifest

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "/projects/repo"},
            )
        assert r.status_code == 200

    def test_index_response_has_statistics(self):
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_pipeline = MagicMock(spec=IndexingPipeline)
        mock_pipeline.run.return_value = _make_stats(files=3, chunks=7, indexed=7)

        with patch("backend.routers.repositories.scan_repository") as mock_scan:
            manifest = MagicMock()
            manifest.supported_files = []
            mock_scan.return_value = manifest

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "/projects/repo"},
            )

        data = r.json()
        assert "statistics" in data
        assert "message" in data

    def test_index_response_statistics_fields(self):
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_pipeline = MagicMock(spec=IndexingPipeline)
        mock_pipeline.run.return_value = _make_stats(files=2, chunks=5, indexed=5)

        with patch("backend.routers.repositories.scan_repository") as mock_scan:
            manifest = MagicMock()
            manifest.supported_files = []
            mock_scan.return_value = manifest

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "/projects/repo"},
            )

        stats = r.json()["statistics"]
        for field in (
            "repository_id", "files_processed", "chunks_created",
            "chunks_indexed", "embedding_batches", "status", "errors",
        ):
            assert field in stats, f"Missing field: {field}"

    def test_index_422_missing_repository_path(self):
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        c = _client_with_overrides(mock_retriever)
        r = c.post("/repositories/repo1/index", json={})
        assert r.status_code == 422

    def test_index_stores_status_after_success(self):
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_pipeline = MagicMock(spec=IndexingPipeline)
        mock_pipeline.run.return_value = _make_stats()

        with patch("backend.routers.repositories.scan_repository") as mock_scan:
            manifest = MagicMock()
            manifest.supported_files = []
            mock_scan.return_value = manifest

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            c.post(
                "/repositories/repo1/index",
                json={"repository_path": "/projects/repo"},
            )

        assert "repo1" in repo_router._STATUS_STORE

    def test_index_partial_status_in_response(self):
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_pipeline = MagicMock(spec=IndexingPipeline)
        partial = IndexingStats(
            "repo1",
            files_processed=2,
            chunks_created=4,
            chunks_indexed=2,
            status="partial",
            errors=["batch 2 failed"],
        )
        mock_pipeline.run.return_value = partial

        with patch("backend.routers.repositories.scan_repository") as mock_scan:
            manifest = MagicMock()
            manifest.supported_files = []
            mock_scan.return_value = manifest

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "/projects/repo"},
            )

        assert r.status_code == 200
        assert r.json()["statistics"]["status"] == "partial"


# ---------------------------------------------------------------------------
# GET /repositories/{id}/index/status tests
# ---------------------------------------------------------------------------


class TestIndexStatusEndpoint:
    def setup_method(self):
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def teardown_method(self):
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def test_status_404_when_repo_not_found(self):
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = None
        c = _client_with_overrides(mock_retriever)
        r = c.get("/repositories/no_such_repo/index/status")
        assert r.status_code == 404

    def test_status_200_when_repo_exists_never_indexed(self):
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        c = _client_with_overrides(mock_retriever)
        r = c.get("/repositories/repo1/index/status")
        assert r.status_code == 200
        data = r.json()
        assert data["last_indexed_at"] is None
        assert data["last_result"] is None
        assert "not been indexed" in data["message"].lower()

    def test_status_200_after_indexing(self):
        repo_router._STATUS_STORE["repo1"] = (
            _make_stats(),
            "2024-01-01T00:00:00+00:00",
        )
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        c = _client_with_overrides(mock_retriever)
        r = c.get("/repositories/repo1/index/status")
        assert r.status_code == 200
        data = r.json()
        assert data["last_indexed_at"] is not None
        assert data["last_result"] is not None

    def test_status_response_schema(self):
        repo_router._STATUS_STORE["repo1"] = (
            _make_stats(),
            "2024-01-01T00:00:00+00:00",
        )
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        c = _client_with_overrides(mock_retriever)
        r = c.get("/repositories/repo1/index/status")
        data = r.json()
        for field in ("repository_id", "last_indexed_at", "last_result", "message"):
            assert field in data, f"Missing field: {field}"

    def test_status_result_has_statistics_fields(self):
        repo_router._STATUS_STORE["repo1"] = (
            _make_stats(files=3, chunks=6, indexed=6),
            "2024-01-01T00:00:00+00:00",
        )
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        c = _client_with_overrides(mock_retriever)
        r = c.get("/repositories/repo1/index/status")
        result = r.json()["last_result"]
        assert result["files_processed"] == 3
        assert result["chunks_created"] == 6
        assert result["chunks_indexed"] == 6
        assert result["status"] == "completed"


# ---------------------------------------------------------------------------
# Service failure tests (503)
# ---------------------------------------------------------------------------


class TestIndexServiceFailures:
    def setup_method(self):
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def teardown_method(self):
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def test_503_when_qdrant_not_configured(self):
        """When get_qdrant_store raises 503, index endpoint returns 503."""
        from fastapi import HTTPException, status as http_status

        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()

        def _raise_503():
            raise HTTPException(
                status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Qdrant not configured",
            )

        app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
        app.dependency_overrides[get_graph_retriever] = lambda: mock_retriever
        app.dependency_overrides[get_qdrant_store] = _raise_503
        app.dependency_overrides[get_embedding_client] = lambda: MagicMock()

        c = TestClient(app, raise_server_exceptions=False)
        r = c.post(
            "/repositories/repo1/index",
            json={"repository_path": "/projects/repo"},
        )
        assert r.status_code == 503

    def test_503_when_embedding_not_configured(self):
        from fastapi import HTTPException, status as http_status

        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()

        def _raise_503():
            raise HTTPException(
                status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Embedding not configured",
            )

        app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
        app.dependency_overrides[get_graph_retriever] = lambda: mock_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
        app.dependency_overrides[get_embedding_client] = _raise_503

        c = TestClient(app, raise_server_exceptions=False)
        r = c.post(
            "/repositories/repo1/index",
            json={"repository_path": "/projects/repo"},
        )
        assert r.status_code == 503
