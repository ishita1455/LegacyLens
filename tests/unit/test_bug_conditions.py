"""
Bug Condition Exploration Tests — Task 1 (Step-10 End-to-End Integration)

These tests encode the EXPECTED CORRECT behaviour for each bug.
On UNFIXED code they are expected to FAIL — failure confirms the bug exists.
Once each bug is fixed the corresponding test will PASS.

**CRITICAL**: Do NOT fix the tests when they fail on unfixed code. Failing here
is the success condition for this exploration phase.

Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10
"""
from __future__ import annotations

import inspect
import logging
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_repo_entity(repo_id="repo-test", name="test_repo"):
    from analyzer.retrieval.graph_retriever import GraphEntity
    return GraphEntity(id=repo_id, label="Repository", properties={"name": name})


def _make_pipeline_mock(status="completed"):
    from analyzer.pipeline.indexing_pipeline import IndexingStats, IndexingPipeline
    mock = MagicMock(spec=IndexingPipeline)
    stats = IndexingStats(
        repository_id="repo-test",
        files_processed=1,
        chunks_created=3,
        chunks_indexed=3,
        embedding_batches=1,
        status=status,
    )
    mock.run.return_value = stats
    return mock


def _client_with_overrides(retriever_mock, pipeline_mock=None):
    from fastapi.testclient import TestClient
    from backend.dependencies import (
        get_graph_retriever,
        get_neo4j_client,
        get_indexing_pipeline,
        get_qdrant_store,
        get_embedding_client,
    )
    from backend.main import app

    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_graph_retriever] = lambda: retriever_mock
    app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
    app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
    if pipeline_mock is not None:
        app.dependency_overrides[get_indexing_pipeline] = lambda: pipeline_mock
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# Bug 1 — After pipeline.run() completes, Neo4j remains empty
#
# Expected on UNFIXED code: build_repository_graph is NEVER called, so
# retriever.list_all_entities() returns [].
# This test asserts the CORRECT behaviour (list is non-empty), so it FAILS
# on unfixed code, proving the bug exists.
# ---------------------------------------------------------------------------

class TestBug1Neo4jEmpty:
    """Bug 1: GraphBuilder is never called after pipeline.run()."""

    def setup_method(self):
        from backend.main import app
        app.dependency_overrides.clear()

    def teardown_method(self):
        from backend.main import app
        from backend.routers import repositories as repo_router
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def test_bug1_build_repository_graph_called_after_pipeline_run(self):
        """
        Property 1 (Bug Condition): After index_repository() completes,
        build_repository_graph SHALL have been called at least once.

        EXPECTED on unfixed code: FAILS (build_repository_graph is never called).

        **Validates: Requirements 1.1, 1.2**
        """
        from analyzer.models.code_intelligence import RepositoryFile, EntityType
        from backend.main import app
        from backend.routers import repositories as repo_router

        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()
        mock_retriever.list_all_entities.return_value = []

        mock_pipeline = _make_pipeline_mock()

        with patch("backend.routers.repositories.scan_repository") as mock_scan, \
             patch("backend.routers.repositories.parse_python"), \
             patch("backend.routers.repositories.extract_python"), \
             patch("analyzer.graph.builder.build_repository_graph") as mock_build_graph, \
             patch("backend.routers.repositories.build_repository_graph", mock_build_graph,
                   create=True):

            manifest = MagicMock()
            # Give it one fake file so the pipeline isn't trivially no-op
            fm = MagicMock()
            fm.language = "python"
            fm.absolute_path = "/projects/repo/main.py"
            fm.sha256 = "abc123"
            manifest.supported_files = [fm]
            mock_scan.return_value = manifest

            # build_repository_graph returns a stub GraphStats
            from analyzer.graph.builder import GraphStats
            mock_build_graph.return_value = GraphStats(
                files_processed=1, classes=0, functions=2, methods=0
            )

            client = _client_with_overrides(mock_retriever, mock_pipeline)
            response = client.post(
                "/repositories/repo-test/index",
                json={"repository_path": "C:\\projects\\repo"},
            )

        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

        # The key assertion: build_repository_graph must have been called
        assert mock_build_graph.called, (
            "BUG 1 CONFIRMED: build_repository_graph was NEVER called after pipeline.run(). "
            "Neo4j will be empty after indexing."
        )


# ---------------------------------------------------------------------------
# Bug 2 — semanticSearch uses POST /retrieval/semantic (wrong method + path)
#
# Expected on UNFIXED code: the function body uses apiClient.post and the
# path is '/retrieval/semantic'. The test asserts CORRECT behaviour (GET to
# /search/semantic), so it FAILS on unfixed code.
# ---------------------------------------------------------------------------

class TestBug2SemanticSearchMethod:
    """Bug 2: semanticSearch uses POST /retrieval/semantic instead of GET /search/semantic."""

    def test_bug2_semantic_search_uses_post_to_retrieval_semantic(self):
        """
        Property 1 (Bug Condition): semanticSearch source SHALL use POST to
        /retrieval/semantic on unfixed code — this test asserts the opposite
        (GET to /search/semantic) so it FAILS, proving the bug.

        **Validates: Requirements 1.3**
        """
        import importlib, importlib.util
        api_path = ROOT / "frontend" / "src" / "services" / "api.js"
        assert api_path.exists(), f"api.js not found at {api_path}"

        source = api_path.read_text(encoding="utf-8")

        # Locate the semanticSearch function block
        start = source.find("export const semanticSearch")
        assert start != -1, "Could not find semanticSearch in api.js"

        # Extract a reasonable window (up to the next export or EOF)
        next_export = source.find("\nexport const", start + 1)
        func_body = source[start:] if next_export == -1 else source[start:next_export]

        # On UNFIXED code: method is POST and path is /retrieval/semantic
        uses_post = "apiClient.post" in func_body
        uses_retrieval_path = "/retrieval/semantic" in func_body

        # Assert the CORRECT (fixed) behaviour — will FAIL on unfixed code
        assert not uses_post, (
            "BUG 2 CONFIRMED: semanticSearch uses POST (should be GET). "
            f"Function body excerpt:\n{func_body[:300]}"
        )
        assert "/search/semantic" in func_body, (
            "BUG 2 CONFIRMED: semanticSearch calls '/retrieval/semantic' "
            "instead of '/search/semantic'. "
            f"Function body excerpt:\n{func_body[:300]}"
        )


# ---------------------------------------------------------------------------
# Bug 3 — SemanticSearch.jsx reads response.results (should be response.items)
#
# Expected on UNFIXED code: the source contains 'response.results'. The test
# asserts the CORRECT field ('response.items'), so it FAILS on unfixed code.
# ---------------------------------------------------------------------------

class TestBug3SemanticSearchResponseField:
    """Bug 3: SemanticSearch.jsx reads response.results instead of response.items."""

    def test_bug3_response_results_is_undefined_for_semantic_search_response(self):
        """
        Property 1 (Bug Condition): Given a SemanticSearchListResponse shape
        {"query":"q","items":[{...}],"count":1}, response.results is undefined
        (does not exist). The test asserts items-based access works, FAILING on
        unfixed code.

        **Validates: Requirements 1.4**
        """
        jsx_path = ROOT / "frontend" / "src" / "pages" / "SemanticSearch.jsx"
        assert jsx_path.exists(), f"SemanticSearch.jsx not found at {jsx_path}"

        source = jsx_path.read_text(encoding="utf-8")

        # On UNFIXED code: source contains 'response.results'
        uses_results_field = "response.results" in source

        # Assert CORRECT behaviour — will FAIL on unfixed code
        assert not uses_results_field, (
            "BUG 3 CONFIRMED: SemanticSearch.jsx reads 'response.results' "
            "but the backend returns 'items'. "
            "setResults() will always receive [] even when items are present."
        )
        assert "response.items" in source, (
            "BUG 3 CONFIRMED: SemanticSearch.jsx does not read 'response.items' "
            "which is the correct field from SemanticSearchListResponse."
        )


# ---------------------------------------------------------------------------
# Bug 4 — ComplexityVisualization.jsx reads response.data.entities (should be items)
#
# Expected on UNFIXED code: the source contains 'response.data.entities'. The
# test asserts the CORRECT field ('response.data.items'), so FAILS on unfixed.
# ---------------------------------------------------------------------------

class TestBug4ComplexityEntityField:
    """Bug 4: ComplexityVisualization.jsx reads response.data.entities."""

    def test_bug4_response_data_entities_is_undefined_for_entity_list_response(self):
        """
        Property 1 (Bug Condition): Given an EntityListResponse shape
        {"items":[{...}],"count":1}, response.data.entities is undefined.
        The test asserts items-based access, FAILING on unfixed code.

        **Validates: Requirements 1.5**
        """
        jsx_path = ROOT / "frontend" / "src" / "pages" / "ComplexityVisualization.jsx"
        assert jsx_path.exists(), f"ComplexityVisualization.jsx not found at {jsx_path}"

        source = jsx_path.read_text(encoding="utf-8")

        # On UNFIXED code: source contains 'response.data.entities'
        uses_entities_field = "response.data.entities" in source

        # Assert CORRECT behaviour — will FAIL on unfixed code
        assert not uses_entities_field, (
            "BUG 4 CONFIRMED: ComplexityVisualization.jsx reads 'response.data.entities' "
            "but EntityListResponse uses 'items'. "
            "The entities array will always be undefined, making complexItems empty."
        )
        assert "response.data.items" in source, (
            "BUG 4 CONFIRMED: ComplexityVisualization.jsx does not read 'response.data.items' "
            "which is the correct field from EntityListResponse."
        )


# ---------------------------------------------------------------------------
# Bug 5 — GraphRetriever.list_repositories uses execute_query (write path)
#
# Expected on UNFIXED code: the source uses execute_query. Test asserts
# execute_read is used, so FAILS on unfixed code.
# ---------------------------------------------------------------------------

class TestBug5ListRepositoriesWriteTransaction:
    """Bug 5: list_repositories uses execute_query instead of execute_read."""

    def test_bug5_list_repositories_uses_execute_query_not_execute_read(self):
        """
        Property 1 (Bug Condition): list_repositories SHALL use execute_query
        on unfixed code (it does). This test asserts the CORRECT behaviour
        (execute_read), so it FAILS on unfixed code.

        **Validates: Requirements 1.6**
        """
        from analyzer.retrieval import graph_retriever

        source = inspect.getsource(graph_retriever.GraphRetriever.list_repositories)

        # On UNFIXED code: execute_query is present, execute_read is absent
        uses_execute_query = "execute_query" in source
        uses_execute_read = "execute_read" in source

        # Assert CORRECT behaviour — will FAIL on unfixed code
        assert not uses_execute_query, (
            "BUG 5 CONFIRMED: list_repositories calls execute_query (write path) "
            "instead of execute_read. This is inconsistent with every other method "
            "in GraphRetriever which use execute_read exclusively."
        )
        assert uses_execute_read, (
            "BUG 5 CONFIRMED: list_repositories does not call execute_read. "
            "It should use execute_read for all read-only queries."
        )


# ---------------------------------------------------------------------------
# Bug 6 — Silent parse failures (no WARNING log, no files_failed counter)
#
# Expected on UNFIXED code: a malformed file raises an exception that is
# swallowed silently — no WARNING is emitted and files_failed is not
# incremented. Test asserts CORRECT behaviour (warning + counter), FAILS.
# ---------------------------------------------------------------------------

class TestBug6SilentParseFailures:
    """Bug 6: Parse failures are swallowed with bare except; no log, no counter."""

    def setup_method(self):
        from backend.main import app
        app.dependency_overrides.clear()

    def teardown_method(self):
        from backend.main import app
        from backend.routers import repositories as repo_router
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def test_bug6_no_warning_logged_and_files_failed_not_incremented_on_parse_error(self):
        """
        Property 1 (Bug Condition): When a file raises during extraction, no
        WARNING is emitted and files_failed is absent/zero in the response.
        Test asserts CORRECT behaviour (warning logged, files_failed==1),
        so it FAILS on unfixed code.

        **Validates: Requirements 1.7**
        """
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()

        mock_pipeline = _make_pipeline_mock()

        warning_records = []

        class CapturingHandler(logging.Handler):
            def emit(self, record):
                if record.levelno == logging.WARNING:
                    warning_records.append(record)

        capturing_handler = CapturingHandler()
        root_logger = logging.getLogger()
        root_logger.addHandler(capturing_handler)
        old_level = root_logger.level
        root_logger.setLevel(logging.WARNING)

        try:
            with patch("backend.routers.repositories.scan_repository") as mock_scan, \
                 patch("backend.routers.repositories.parse_python") as mock_parse, \
                 patch("backend.routers.repositories.extract_python") as mock_extract:

                # Set up one malformed Python file that raises on extraction
                fm = MagicMock()
                fm.language = "python"
                fm.absolute_path = "/projects/repo/broken.py"
                fm.sha256 = "deadbeef"
                manifest = MagicMock()
                manifest.supported_files = [fm]
                mock_scan.return_value = manifest

                # parse succeeds, extract raises — simulating a broken file
                mock_parse.return_value = MagicMock()
                mock_extract.side_effect = ValueError("Malformed AST node")

                client = _client_with_overrides(mock_retriever, mock_pipeline)
                response = client.post(
                    "/repositories/repo-test/index",
                    json={"repository_path": "C:\\projects\\repo"},
                )
        finally:
            root_logger.removeHandler(capturing_handler)
            root_logger.setLevel(old_level)

        assert response.status_code == 200

        # Assert CORRECT behaviour: WARNING must be emitted for the parse failure
        assert len(warning_records) > 0, (
            "BUG 6 CONFIRMED: No WARNING was logged when a file failed to parse. "
            "The exception was silently swallowed with bare 'except Exception: pass'."
        )

        stats = response.json().get("statistics", {})
        files_failed = stats.get("files_failed")
        assert files_failed is not None and files_failed >= 1, (
            f"BUG 6 CONFIRMED: 'files_failed' is '{files_failed}' in the response statistics. "
            "The parse failure counter is not tracked — "
            "callers cannot distinguish parse errors from discovery misses."
        )


# ---------------------------------------------------------------------------
# Bug 7 — IndexingStats missing graph_nodes_created field
#
# Expected on UNFIXED code: IndexingStats dataclass does NOT have the field.
# Test asserts it DOES have the field, so FAILS on unfixed code.
# ---------------------------------------------------------------------------

class TestBug7IndexingStatsMissingFields:
    """Bug 7: IndexingStats is missing graph_nodes_created and related fields."""

    def test_bug7_graph_nodes_created_attribute_missing_from_indexing_stats(self):
        """
        Property 1 (Bug Condition): IndexingStats() does NOT have
        'graph_nodes_created' attribute on unfixed code. Test asserts it DOES,
        so FAILS on unfixed code.

        **Validates: Requirements 1.8**
        """
        from analyzer.pipeline.indexing_pipeline import IndexingStats

        stats = IndexingStats(repository_id="r")

        assert hasattr(stats, "graph_nodes_created"), (
            "BUG 7 CONFIRMED: IndexingStats has no 'graph_nodes_created' field. "
            "Neo4j graph metrics cannot be reported in the IndexResponse."
        )
        assert hasattr(stats, "graph_relationships_created"), (
            "BUG 7 CONFIRMED: IndexingStats has no 'graph_relationships_created' field."
        )
        assert hasattr(stats, "files_discovered"), (
            "BUG 7 CONFIRMED: IndexingStats has no 'files_discovered' field. "
            "Callers cannot distinguish 'no files found' from 'files found but failed to parse'."
        )
        assert hasattr(stats, "files_failed"), (
            "BUG 7 CONFIRMED: IndexingStats has no 'files_failed' field."
        )


# ---------------------------------------------------------------------------
# Bug 8 — Out-of-mount path reaches scan_repository instead of returning 422
#
# Expected on UNFIXED code: a path like C:\\Users\\test\\repo passes through
# translate_to_container_path unchanged (no volume-mount mapping), and
# scan_repository is called — which raises RepositoryScanError. No HTTP 422
# with an actionable message is returned before scan.
# The test asserts the CORRECT behaviour (HTTP 422 returned, scan never called).
# ---------------------------------------------------------------------------

class TestBug8OutOfMountPathNotRejected:
    """Bug 8: Paths outside C:\\projects\\ reach scan_repository instead of returning 422."""

    def setup_method(self):
        from backend.main import app
        app.dependency_overrides.clear()

    def teardown_method(self):
        from backend.main import app
        from backend.routers import repositories as repo_router
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def test_bug8_out_of_mount_path_returns_422_not_scan_error(self):
        """
        Property 1 (Bug Condition): Submitting repository_path outside
        C:\\projects\\ SHALL return HTTP 422 BEFORE scan_repository is called.
        On unfixed code scan_repository is reached and raises RepositoryScanError
        which maps to HTTP 422 — but scan IS called. The test distinguishes
        this by asserting scan_repository is NEVER called.

        **Validates: Requirements 1.10**
        """
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity()

        mock_pipeline = _make_pipeline_mock()

        with patch("backend.routers.repositories.scan_repository") as mock_scan:
            from analyzer.ingestion.scanner import RepositoryScanError
            mock_scan.side_effect = RepositoryScanError("Path not found inside container")

            client = _client_with_overrides(mock_retriever, mock_pipeline)
            response = client.post(
                "/repositories/repo-test/index",
                json={"repository_path": "C:\\Users\\test\\repo"},
            )

        # On UNFIXED code: scan_repository IS called (raises RepositoryScanError → 422)
        # On FIXED code: scan_repository is NEVER called (422 returned early)
        assert not mock_scan.called, (
            "BUG 8 CONFIRMED: scan_repository WAS called for an out-of-mount path "
            "'C:\\\\Users\\\\test\\\\repo'. "
            "The endpoint should return HTTP 422 with an actionable message "
            "BEFORE attempting to scan. Without the guard, the error message is "
            "a cryptic OS-level failure instead of a clear volume-mount explanation."
        )

        assert response.status_code == 422, (
            f"Expected HTTP 422 (Unprocessable Entity) for an out-of-mount path, "
            f"got {response.status_code}: {response.text}"
        )

        # The 422 detail should mention Docker/volume mount when fixed
        detail = response.json().get("detail", "")
        assert "projects" in detail.lower() or "container" in detail.lower() or \
               "volume" in detail.lower() or "mount" in detail.lower(), (
            f"BUG 8 CONFIRMED: HTTP 422 was returned but the detail message does not "
            f"explain the Docker volume mount constraint. Got: '{detail}'"
        )
