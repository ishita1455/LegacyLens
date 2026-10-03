"""
Unit tests for repository indexing backend fixes.

Covers:
- build_repository_graph called after pipeline.run()
- graph stats reflected in IndexResponse
- parse failure logged and counted
- files_discovered in response
- out-of-mount path returns 422
- C:\\projects\\ path not rejected
- list_repositories uses execute_read
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.graph.builder import GraphStats
from analyzer.pipeline.indexing_pipeline import IndexingPipeline, IndexingStats
from analyzer.retrieval.graph_retriever import GraphEntity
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


def _make_manifest(supported_files=None):
    manifest = MagicMock()
    manifest.supported_files = supported_files if supported_files is not None else []
    return manifest


def _client_with_overrides(retriever_mock, pipeline_mock=None):
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_graph_retriever] = lambda: retriever_mock
    app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
    app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
    if pipeline_mock is not None:
        app.dependency_overrides[get_indexing_pipeline] = lambda: pipeline_mock
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# Test class
# ---------------------------------------------------------------------------


class TestRepositoriesIndexFixes:
    def setup_method(self):
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def teardown_method(self):
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    # ------------------------------------------------------------------
    # 1. build_repository_graph is called after pipeline.run()
    # ------------------------------------------------------------------

    def test_graph_builder_called_after_pipeline_run(self):
        """build_repository_graph must be called exactly once after pipeline.run()."""
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_retriever._client = MagicMock()

        mock_pipeline = MagicMock(spec=IndexingPipeline)
        mock_pipeline.run.return_value = _make_stats()

        with patch("backend.routers.repositories.scan_repository") as mock_scan, \
             patch("backend.routers.repositories.build_repository_graph") as mock_build, \
             patch("backend.routers.repositories.GraphSchema"):
            mock_scan.return_value = _make_manifest()
            mock_build.return_value = GraphStats()

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "/projects/repo"},
            )

        assert r.status_code == 200
        mock_build.assert_called_once()
        call_kwargs = mock_build.call_args.kwargs
        assert call_kwargs["repository_id"] == "repo1"

    # ------------------------------------------------------------------
    # 2. graph stats reflected in IndexResponse
    # ------------------------------------------------------------------

    def test_graph_stats_reflected_in_response(self):
        """graph_nodes_created = files_processed + classes + functions + methods."""
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_retriever._client = MagicMock()

        mock_pipeline = MagicMock(spec=IndexingPipeline)
        mock_pipeline.run.return_value = _make_stats()

        graph_stats = GraphStats(
            files_processed=2,
            classes=1,
            functions=3,
            methods=4,
        )
        expected_nodes = 2 + 1 + 3 + 4  # = 10

        with patch("backend.routers.repositories.scan_repository") as mock_scan, \
             patch("backend.routers.repositories.build_repository_graph") as mock_build, \
             patch("backend.routers.repositories.GraphSchema"):
            mock_scan.return_value = _make_manifest()
            mock_build.return_value = graph_stats

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "/projects/repo"},
            )

        assert r.status_code == 200
        stats = r.json()["statistics"]
        assert stats["graph_nodes_created"] == expected_nodes

    # ------------------------------------------------------------------
    # 3. parse failure logged and counted
    # ------------------------------------------------------------------

    def test_parse_failure_logged_and_counted(self, caplog):
        """A parse exception must emit a WARNING log and increment files_failed."""
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_retriever._client = MagicMock()

        mock_pipeline = MagicMock(spec=IndexingPipeline)
        mock_pipeline.run.return_value = _make_stats(files=0)

        # One supported Python file whose parse raises
        bad_file = MagicMock()
        bad_file.language = "python"
        bad_file.absolute_path = "/projects/repo/bad.py"
        bad_file.sha256 = "deadbeef"

        with patch("backend.routers.repositories.scan_repository") as mock_scan, \
             patch("backend.routers.repositories.parse_python",
                   side_effect=ValueError("syntax error")), \
             patch("backend.routers.repositories.build_repository_graph",
                   return_value=GraphStats()), \
             patch("backend.routers.repositories.GraphSchema"), \
             caplog.at_level(logging.WARNING, logger="backend.routers.repositories"):
            mock_scan.return_value = _make_manifest(supported_files=[bad_file])

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "/projects/repo"},
            )

        assert r.status_code == 200
        assert r.json()["statistics"]["files_failed"] == 1
        # At least one WARNING record for the bad file
        warnings = [
            rec for rec in caplog.records
            if rec.levelno == logging.WARNING
        ]
        assert len(warnings) >= 1

    # ------------------------------------------------------------------
    # 4. files_discovered in response
    # ------------------------------------------------------------------

    def test_files_discovered_in_response(self):
        """statistics.files_discovered must equal len(manifest.supported_files)."""
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_retriever._client = MagicMock()

        mock_pipeline = MagicMock(spec=IndexingPipeline)
        mock_pipeline.run.return_value = _make_stats()

        # Three supported files (language=other so extraction skipped cleanly)
        supported_files = [MagicMock(language="go") for _ in range(3)]

        with patch("backend.routers.repositories.scan_repository") as mock_scan, \
             patch("backend.routers.repositories.build_repository_graph",
                   return_value=GraphStats()), \
             patch("backend.routers.repositories.GraphSchema"):
            mock_scan.return_value = _make_manifest(supported_files=supported_files)

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "/projects/repo"},
            )

        assert r.status_code == 200
        assert r.json()["statistics"]["files_discovered"] == 3

    # ------------------------------------------------------------------
    # 5. out-of-mount path returns 422 (scan_repository never called)
    # ------------------------------------------------------------------

    def test_out_of_mount_path_returns_422(self):
        """Paths outside C:\\projects\\ must return 422 before scan_repository is called."""
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()

        with patch("backend.routers.repositories.scan_repository") as mock_scan:
            c = _client_with_overrides(mock_retriever)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "C:\\Users\\x\\repo"},
            )

        assert r.status_code == 422
        mock_scan.assert_not_called()

    # ------------------------------------------------------------------
    # 6. C:\\projects\\ path is NOT rejected
    # ------------------------------------------------------------------

    def test_projects_path_not_rejected(self):
        """C:\\projects\\myrepo must NOT produce a 422 (mount path is valid)."""
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_retriever._client = MagicMock()

        mock_pipeline = MagicMock(spec=IndexingPipeline)
        mock_pipeline.run.return_value = _make_stats()

        with patch("backend.routers.repositories.scan_repository") as mock_scan, \
             patch("backend.routers.repositories.build_repository_graph",
                   return_value=GraphStats()), \
             patch("backend.routers.repositories.GraphSchema"):
            mock_scan.return_value = _make_manifest()

            c = _client_with_overrides(mock_retriever, mock_pipeline)
            r = c.post(
                "/repositories/repo1/index",
                json={"repository_path": "C:\\projects\\myrepo"},
            )

        # Must not be a 422 caused by the mount-path guard
        assert r.status_code != 422
        # scan_repository must have been reached
        mock_scan.assert_called_once()

    # ------------------------------------------------------------------
    # 7. list_repositories uses execute_read, not execute_query
    # ------------------------------------------------------------------

    def test_list_repositories_uses_execute_read(self):
        """GraphRetriever.list_repositories must call execute_read, not execute_query."""
        from analyzer.retrieval.graph_retriever import GraphRetriever

        mock_client = MagicMock()
        mock_client.execute_read.return_value = []

        retriever = GraphRetriever(mock_client)
        retriever.list_repositories()

        mock_client.execute_read.assert_called_once()
        mock_client.execute_query.assert_not_called()
