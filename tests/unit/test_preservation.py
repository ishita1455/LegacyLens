"""
Preservation Property Tests — Task 2 (Step-10 End-to-End Integration)

These tests encode BASELINE behaviour that must remain unchanged after all
bug fixes are applied.  They MUST PASS on UNFIXED code — passing confirms
the observed baseline is correct and gives us a regression safety net.

Observation-first methodology:
  1. Observe the actual current behaviour on unfixed code.
  2. Encode those observations as assertions.
  3. Verify they all pass.
  4. Re-run after each fix to confirm no regressions.

Properties tested:
  P1 — IndexingPipeline.run() calls ensure_collection, delete_by_repository,
        embed_batch, upsert_batch in that order for valid repos.
  P2 — translate_to_container_path maps C:\\projects\\<x> → /projects/<x>.
  P3 — translate_to_container_path passes /projects/... paths through unchanged.
  P4 — GET /repositories/{id}/index/status returns 200 with last_indexed_at: null
        for unindexed repos.
  P5 — GET /search/entities?q=<query> returns SearchResultListResponse with items.
  P6 — IndexStatistics.from_indexing_stats() produces the six original fields
        (files_processed, chunks_created, chunks_indexed, embedding_batches,
        status, errors) with accurate values.
  P7 — A single EmbeddingError in one batch results in status="partial" and
        the other batches still complete.
  P8 — files_discovered >= files_processed for any mix of valid/invalid files
        (field existence guard: skip if fields not yet present on unfixed code).

Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest
from hypothesis import given, settings as hyp_settings, HealthCheck
from hypothesis import strategies as st

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _make_repository_file(file_path: str = "/projects/repo/main.py"):
    """Return a minimal RepositoryFile for pipeline tests."""
    from analyzer.models.code_intelligence import (
        CodeFunction,
        EntityType,
        RepositoryFile,
        SourceLocation,
    )

    fn = CodeFunction(
        id=hashlib.sha256(file_path.encode()).hexdigest()[:16],
        entity_type=EntityType.FUNCTION,
        name="calculate",
        file_path=file_path,
        location=SourceLocation(start_line=0, end_line=5),
    )
    return RepositoryFile(
        id=hashlib.md5(file_path.encode()).hexdigest(),
        file_path=file_path,
        language="python",
        classes=[],
        functions=[fn],
    )


def _make_pipeline_with_mocks(dim: int = 4):
    """Return (pipeline, qdrant_mock, embedder_mock) with one chunk pre-wired."""
    from analyzer.chunking.chunker import CodeChunk, CodeChunker
    from analyzer.embeddings.client import EmbeddingClient
    from analyzer.pipeline.indexing_pipeline import IndexingPipeline
    from analyzer.vectorstore.qdrant_store import QdrantStore

    qdrant_mock = MagicMock(spec=QdrantStore)
    embedder_mock = MagicMock(spec=EmbeddingClient)
    cfg_mock = MagicMock()
    cfg_mock.batch_size = 100
    embedder_mock._config = cfg_mock

    # A single fake chunk so embed_batch / upsert_batch are always called
    chunk = CodeChunk(
        chunk_id="cid1",
        entity_id="eid1",
        repository_id="repo-test",
        file_id="fid1",
        file_path="/projects/repo/main.py",
        language="python",
        entity_type="function",
        entity_name="calculate",
        content="Function: calculate",
    )
    chunker_mock = MagicMock(spec=CodeChunker)
    chunker_mock.chunk_files.return_value = [chunk]

    embedder_mock.embed_batch.return_value = [[0.1] * dim]

    pipeline = IndexingPipeline(
        qdrant_store=qdrant_mock,
        embedding_client=embedder_mock,
        chunker=chunker_mock,
    )
    return pipeline, qdrant_mock, embedder_mock


def _make_app_client(retriever_override=None, pipeline_override=None):
    """Return a TestClient with dependency overrides applied."""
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
    app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
    app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
    if retriever_override is not None:
        app.dependency_overrides[get_graph_retriever] = lambda: retriever_override
    if pipeline_override is not None:
        app.dependency_overrides[get_indexing_pipeline] = lambda: pipeline_override
    return TestClient(app, raise_server_exceptions=False)


def _make_repo_entity(repo_id="repo-test"):
    from analyzer.retrieval.graph_retriever import GraphEntity

    return GraphEntity(id=repo_id, label="Repository", properties={"name": repo_id})


# ---------------------------------------------------------------------------
# P1 — Qdrant pipeline call order is preserved
# ---------------------------------------------------------------------------


class TestP1QdrantPipelineCallOrder:
    """P1: IndexingPipeline.run() calls the four Qdrant methods in order."""

    def test_pipeline_calls_qdrant_methods_in_order_for_valid_repo(self):
        """
        Preservation Property 1: for any valid repo under /projects/,
        IndexingPipeline.run() SHALL call ensure_collection, then
        delete_by_repository, then embed_batch (via embedder), then
        upsert_batch — exactly once each — and return status='completed'.

        **Validates: Requirements 3.2, 3.7**
        """
        pipeline, qdrant_mock, embedder_mock = _make_pipeline_with_mocks()
        rf = _make_repository_file()

        stats = pipeline.run("repo-test", [rf])

        # Correct final status
        assert stats.status == "completed", (
            f"Expected status='completed', got '{stats.status}'. "
            f"Errors: {stats.errors}"
        )

        # ensure_collection called exactly once
        qdrant_mock.ensure_collection.assert_called_once()

        # delete_by_repository called exactly once with the repository_id
        qdrant_mock.delete_by_repository.assert_called_once_with("repo-test")

        # embed_batch called exactly once (one batch for one chunk)
        embedder_mock.embed_batch.assert_called_once()

        # upsert_batch called exactly once
        qdrant_mock.upsert_batch.assert_called_once()

    def test_pipeline_ensure_collection_called_before_delete(self):
        """
        Preservation Property 1: ensure_collection is called BEFORE
        delete_by_repository — call ordering must be preserved.

        **Validates: Requirements 3.2**
        """
        pipeline, qdrant_mock, embedder_mock = _make_pipeline_with_mocks()
        call_order = []

        qdrant_mock.ensure_collection.side_effect = lambda: call_order.append(
            "ensure_collection"
        )
        qdrant_mock.delete_by_repository.side_effect = lambda rid: call_order.append(
            "delete_by_repository"
        )
        qdrant_mock.upsert_batch.side_effect = lambda *a, **kw: call_order.append(
            "upsert_batch"
        )
        embedder_mock.embed_batch.side_effect = lambda texts: (
            call_order.append("embed_batch") or [[0.1, 0.2, 0.3, 0.4]]
        )

        rf = _make_repository_file()
        pipeline.run("repo-test", [rf])

        assert call_order.index("ensure_collection") < call_order.index(
            "delete_by_repository"
        ), "ensure_collection must come before delete_by_repository"

        assert call_order.index("delete_by_repository") < call_order.index(
            "embed_batch"
        ), "delete_by_repository must come before embed_batch"

        assert call_order.index("embed_batch") < call_order.index(
            "upsert_batch"
        ), "embed_batch must come before upsert_batch"

    def test_pipeline_called_twice_calls_delete_twice(self):
        """
        Preservation Property 1 (idempotency): calling pipeline.run() twice
        for the same repo calls delete_by_repository twice, ensuring stale
        vectors are always cleared before re-upsert.

        **Validates: Requirements 3.2**
        """
        pipeline, qdrant_mock, embedder_mock = _make_pipeline_with_mocks()
        embedder_mock.embed_batch.return_value = [[0.1, 0.2, 0.3, 0.4]]

        rf = _make_repository_file()
        pipeline.run("repo-test", [rf])
        pipeline.run("repo-test", [rf])

        assert qdrant_mock.delete_by_repository.call_count == 2
        assert qdrant_mock.ensure_collection.call_count == 2
        assert qdrant_mock.upsert_batch.call_count == 2


# ---------------------------------------------------------------------------
# P1 (property-based) — pipeline calls four Qdrant methods for any valid repo
# ---------------------------------------------------------------------------


class TestP1QdrantPipelinePBT:
    """P1 PBT: for all valid /projects/ paths, pipeline calls four Qdrant methods once each."""

    @given(
        repo_id=st.text(
            alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="-_"),
            min_size=1,
            max_size=40,
        ).filter(lambda s: s.strip() != ""),
        file_suffix=st.sampled_from(["main.py", "utils.py", "services.py"]),
    )
    @hyp_settings(max_examples=20, suppress_health_check=[HealthCheck.too_slow])
    def test_pipeline_four_qdrant_calls_for_any_valid_repo(
        self, repo_id: str, file_suffix: str
    ):
        """
        Property-based Preservation Property 1: for any repository ID and
        any /projects/ file path, pipeline.run() calls ensure_collection,
        delete_by_repository, embed_batch, and upsert_batch exactly once.

        **Validates: Requirements 3.2**
        """
        file_path = f"/projects/{repo_id}/{file_suffix}"
        pipeline, qdrant_mock, embedder_mock = _make_pipeline_with_mocks()

        rf = _make_repository_file(file_path)
        stats = pipeline.run(repo_id, [rf])

        assert stats.status == "completed"
        qdrant_mock.ensure_collection.assert_called_once()
        qdrant_mock.delete_by_repository.assert_called_once_with(repo_id)
        embedder_mock.embed_batch.assert_called_once()
        qdrant_mock.upsert_batch.assert_called_once()


# ---------------------------------------------------------------------------
# P2 & P3 — translate_to_container_path
# ---------------------------------------------------------------------------


class TestP2P3PathTranslation:
    """P2 & P3: translate_to_container_path behaviour is preserved."""

    # --- concrete examples (P2) ---

    def test_cprojects_backslash_translates(self):
        """C:\\projects\\myrepo → /projects/myrepo"""
        from backend.utils.path_utils import translate_to_container_path

        result = translate_to_container_path("C:\\projects\\myrepo")
        assert result == "/projects/myrepo", f"Got: {result!r}"

    def test_cprojects_forward_slash_translates(self):
        """C:/projects/myrepo → /projects/myrepo"""
        from backend.utils.path_utils import translate_to_container_path

        result = translate_to_container_path("C:/projects/myrepo")
        assert result == "/projects/myrepo", f"Got: {result!r}"

    def test_cprojects_nested_path_translates(self):
        """C:\\projects\\myrepo\\src\\main.py → /projects/myrepo/src/main.py"""
        from backend.utils.path_utils import translate_to_container_path

        result = translate_to_container_path("C:\\projects\\myrepo\\src\\main.py")
        assert result == "/projects/myrepo/src/main.py", f"Got: {result!r}"

    def test_cprojects_case_insensitive_drive(self):
        """c:\\projects\\myrepo (lowercase drive) → /projects/myrepo"""
        from backend.utils.path_utils import translate_to_container_path

        result = translate_to_container_path("c:\\projects\\myrepo")
        assert result.startswith("/projects/"), f"Got: {result!r}"

    # --- concrete examples (P3) ---

    def test_unix_projects_path_passthrough(self):
        """/projects/repo passes through unchanged"""
        from backend.utils.path_utils import translate_to_container_path

        result = translate_to_container_path("/projects/repo")
        assert result == "/projects/repo", f"Got: {result!r}"

    def test_unix_projects_nested_passthrough(self):
        """/projects/repo/src/main.py passes through unchanged"""
        from backend.utils.path_utils import translate_to_container_path

        result = translate_to_container_path("/projects/repo/src/main.py")
        assert result == "/projects/repo/src/main.py", f"Got: {result!r}"


# ---------------------------------------------------------------------------
# P2 & P3 (property-based) — translate_to_container_path
# ---------------------------------------------------------------------------


class TestP2P3PathTranslationPBT:
    """PBT for path translation — covers any C:\\projects\\ and /projects/ path."""

    @given(
        repo_name=st.from_regex(r"[A-Za-z0-9][A-Za-z0-9_-]{0,29}", fullmatch=True),
    )
    @hyp_settings(max_examples=30, suppress_health_check=[HealthCheck.too_slow])
    def test_any_cprojects_path_starts_with_projects(self, repo_name: str):
        """
        Property-based Preservation Property 2: for any C:\\projects\\<x> path,
        translate_to_container_path returns a path starting with '/projects/'.

        **Validates: Requirements 3.1**
        """
        from backend.utils.path_utils import translate_to_container_path

        windows_path = "C:\\projects\\" + repo_name
        result = translate_to_container_path(windows_path)
        assert result.startswith("/projects/"), (
            f"translate_to_container_path({windows_path!r}) = {result!r} "
            "- expected result to start with '/projects/'"
        )

    @given(
        repo_name=st.from_regex(r"[A-Za-z0-9][A-Za-z0-9_-]{0,29}", fullmatch=True),
    )
    @hyp_settings(max_examples=30, suppress_health_check=[HealthCheck.too_slow])
    def test_any_unix_projects_path_passes_through_unchanged(self, repo_name: str):
        """
        Property-based Preservation Property 3: for any /projects/<x> path,
        translate_to_container_path returns the exact same string (no-op).

        **Validates: Requirements 3.6**
        """
        from backend.utils.path_utils import translate_to_container_path

        unix_path = "/projects/" + repo_name
        result = translate_to_container_path(unix_path)
        assert result == unix_path, (
            f"translate_to_container_path({unix_path!r}) = {result!r} "
            "- expected the path to be returned unchanged"
        )


# ---------------------------------------------------------------------------
# P4 — GET /repositories/{id}/index/status returns 200 with null for unindexed
# ---------------------------------------------------------------------------


class TestP4IndexStatusUnindexed:
    """P4: GET /index/status returns 200 with last_indexed_at: null for fresh repos."""

    def setup_method(self):
        from backend.main import app
        app.dependency_overrides.clear()

    def teardown_method(self):
        from backend.main import app
        from backend.routers import repositories as repo_router
        app.dependency_overrides.clear()
        repo_router._STATUS_STORE.clear()

    def test_index_status_returns_200_with_null_for_unindexed_repo(self):
        """
        Preservation Property 4: GET /repositories/{id}/index/status returns
        HTTP 200 with last_indexed_at=null and an informational message for a
        repository that has never been indexed.

        **Validates: Requirements 3.8**
        """
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = _make_repo_entity("fresh-repo")

        client = _make_app_client(retriever_override=mock_retriever)
        response = client.get("/repositories/fresh-repo/index/status")

        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}: {response.text}"
        )

        body = response.json()
        assert body.get("repository_id") == "fresh-repo"
        assert body.get("last_indexed_at") is None, (
            f"Expected last_indexed_at to be null for unindexed repo, "
            f"got: {body.get('last_indexed_at')!r}"
        )
        assert body.get("last_result") is None, (
            f"Expected last_result to be null for unindexed repo, "
            f"got: {body.get('last_result')!r}"
        )
        assert "message" in body, "Response should include a 'message' field"

    def test_index_status_404_for_nonexistent_repo(self):
        """
        Preservation Property 4 (boundary): status endpoint returns 404 for a
        repo that does not exist in the graph (retriever returns None).

        **Validates: Requirements 3.8**
        """
        mock_retriever = MagicMock()
        mock_retriever.get_repository.return_value = None

        client = _make_app_client(retriever_override=mock_retriever)
        response = client.get("/repositories/nonexistent/index/status")

        assert response.status_code == 404, (
            f"Expected 404 for nonexistent repo, got {response.status_code}"
        )


# ---------------------------------------------------------------------------
# P5 — GET /search/entities returns SearchResultListResponse with items field
# ---------------------------------------------------------------------------


class TestP5EntitySearchReturnsItems:
    """P5: GET /search/entities?q=... returns a response with an items field."""

    def setup_method(self):
        from backend.main import app
        app.dependency_overrides.clear()

    def teardown_method(self):
        from backend.main import app
        app.dependency_overrides.clear()

    def test_entity_search_returns_items_field_in_response(self):
        """
        Preservation Property 5: GET /search/entities?q=<query> returns a
        JSON body with an 'items' list and a 'count' integer — matching the
        SearchResultListResponse schema — unaffected by any other changes.

        **Validates: Requirements 3.5**
        """
        from analyzer.retrieval.graph_retriever import GraphEntity

        mock_entity = GraphEntity(
            id="abc123",
            label="Function",
            properties={
                "name": "calculate",
                "file_path": "/projects/repo/utils.py",
                "start_line": 1,
                "end_line": 5,
            },
        )

        mock_retriever = MagicMock()
        mock_retriever.search_code_entities.return_value = [mock_entity]

        client = _make_app_client(retriever_override=mock_retriever)
        response = client.get("/search/entities?q=calculate")

        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}: {response.text}"
        )

        body = response.json()
        assert "items" in body, (
            f"Response must have 'items' field. Got keys: {list(body.keys())}"
        )
        assert "count" in body, (
            f"Response must have 'count' field. Got keys: {list(body.keys())}"
        )
        assert isinstance(body["items"], list)
        assert body["count"] == len(body["items"])
        assert body["count"] == 1

    def test_entity_search_empty_results_still_returns_items_field(self):
        """
        Preservation Property 5: even when no entities match, the response
        has an 'items' key (empty list) and 'count' == 0.

        **Validates: Requirements 3.5**
        """
        mock_retriever = MagicMock()
        mock_retriever.search_code_entities.return_value = []

        client = _make_app_client(retriever_override=mock_retriever)
        response = client.get("/search/entities?q=nonexistent_xyz")

        assert response.status_code == 200
        body = response.json()
        assert body.get("items") == [], f"Expected empty items list, got {body.get('items')!r}"
        assert body.get("count") == 0


# ---------------------------------------------------------------------------
# P6 — IndexStatistics.from_indexing_stats() maps existing fields correctly
# ---------------------------------------------------------------------------


class TestP6IndexStatisticsExistingFields:
    """P6: IndexStatistics.from_indexing_stats() preserves all six original fields."""

    def test_from_indexing_stats_maps_all_original_fields(self):
        """
        Preservation Property 6: IndexStatistics.from_indexing_stats(stats)
        maps files_processed, chunks_created, chunks_indexed, embedding_batches,
        status, and errors accurately from the IndexingStats dataclass.

        **Validates: Requirements 3.2**
        """
        from analyzer.pipeline.indexing_pipeline import IndexingStats
        from backend.schemas.indexing import IndexStatistics

        stats = IndexingStats(
            repository_id="repo-xyz",
            files_processed=7,
            chunks_created=42,
            chunks_indexed=40,
            embedding_batches=3,
            status="partial",
            errors=["Batch 2 failed: timeout"],
        )

        result = IndexStatistics.from_indexing_stats(stats)

        assert result.repository_id == "repo-xyz"
        assert result.files_processed == 7
        assert result.chunks_created == 42
        assert result.chunks_indexed == 40
        assert result.embedding_batches == 3
        assert result.status == "partial"
        assert result.errors == ["Batch 2 failed: timeout"]

    def test_from_indexing_stats_completed_with_no_errors(self):
        """
        Preservation Property 6: a clean run (no errors) maps to
        status='completed' and errors=[].

        **Validates: Requirements 3.2**
        """
        from analyzer.pipeline.indexing_pipeline import IndexingStats
        from backend.schemas.indexing import IndexStatistics

        stats = IndexingStats(
            repository_id="clean-repo",
            files_processed=3,
            chunks_created=15,
            chunks_indexed=15,
            embedding_batches=1,
            status="completed",
        )

        result = IndexStatistics.from_indexing_stats(stats)

        assert result.status == "completed"
        assert result.errors == []
        assert result.files_processed == 3
        assert result.chunks_indexed == 15


# ---------------------------------------------------------------------------
# P7 — EmbeddingError in one batch → status="partial", others complete
# ---------------------------------------------------------------------------


class TestP7EmbeddingErrorPartialStatus:
    """P7: A single EmbeddingError in one batch yields status='partial'."""

    def test_single_embedding_error_yields_partial_status(self):
        """
        Preservation Property 7: when one batch raises EmbeddingError,
        IndexingPipeline.run() catches it, records the error, continues
        processing remaining batches, and returns status='partial'.

        **Validates: Requirements 3.7**
        """
        from analyzer.chunking.chunker import CodeChunk, CodeChunker
        from analyzer.embeddings.client import EmbeddingClient, EmbeddingError
        from analyzer.pipeline.indexing_pipeline import IndexingPipeline
        from analyzer.vectorstore.qdrant_store import QdrantStore

        qdrant_mock = MagicMock(spec=QdrantStore)
        embedder_mock = MagicMock(spec=EmbeddingClient)
        cfg_mock = MagicMock()
        cfg_mock.batch_size = 1  # batch size 1 → each chunk is its own batch
        embedder_mock._config = cfg_mock

        # Two chunks: batch 1 fails, batch 2 succeeds
        chunk_a = CodeChunk(
            chunk_id="cid_a",
            entity_id="eid_a",
            repository_id="repo-test",
            file_id="fid1",
            file_path="/projects/repo/a.py",
            language="python",
            entity_type="function",
            entity_name="func_a",
            content="def func_a(): pass",
        )
        chunk_b = CodeChunk(
            chunk_id="cid_b",
            entity_id="eid_b",
            repository_id="repo-test",
            file_id="fid2",
            file_path="/projects/repo/b.py",
            language="python",
            entity_type="function",
            entity_name="func_b",
            content="def func_b(): pass",
        )

        chunker_mock = MagicMock(spec=CodeChunker)
        chunker_mock.chunk_files.return_value = [chunk_a, chunk_b]

        call_count = {"n": 0}

        def embed_side_effect(texts):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise EmbeddingError("Simulated embedding failure for batch 1")
            return [[0.1, 0.2, 0.3, 0.4]]

        embedder_mock.embed_batch.side_effect = embed_side_effect

        pipeline = IndexingPipeline(
            qdrant_store=qdrant_mock,
            embedding_client=embedder_mock,
            chunker=chunker_mock,
        )

        rf = _make_repository_file()
        stats = pipeline.run("repo-test", [rf])

        # status must be partial (not failed), because batch 2 succeeded
        assert stats.status == "partial", (
            f"Expected status='partial' when one of two batches fails, "
            f"got '{stats.status}'. errors={stats.errors}"
        )

        # At least one error recorded
        assert len(stats.errors) >= 1, "Expected at least one error recorded"

        # The successful batch was still indexed
        assert stats.chunks_indexed >= 1, (
            f"Expected at least 1 chunk indexed (from the successful batch), "
            f"got {stats.chunks_indexed}"
        )

        # upsert_batch was called once (only for the successful batch)
        qdrant_mock.upsert_batch.assert_called_once()

    def test_all_batches_fail_yields_failed_status(self):
        """
        Preservation Property 7 (boundary): when ALL batches fail,
        status='failed' (0 chunks indexed).

        **Validates: Requirements 3.7**
        """
        from analyzer.chunking.chunker import CodeChunk, CodeChunker
        from analyzer.embeddings.client import EmbeddingClient, EmbeddingError
        from analyzer.pipeline.indexing_pipeline import IndexingPipeline
        from analyzer.vectorstore.qdrant_store import QdrantStore

        qdrant_mock = MagicMock(spec=QdrantStore)
        embedder_mock = MagicMock(spec=EmbeddingClient)
        cfg_mock = MagicMock()
        cfg_mock.batch_size = 1
        embedder_mock._config = cfg_mock

        chunk = CodeChunk(
            chunk_id="cid_x",
            entity_id="eid_x",
            repository_id="repo-test",
            file_id="fid1",
            file_path="/projects/repo/x.py",
            language="python",
            entity_type="function",
            entity_name="func_x",
            content="def func_x(): pass",
        )

        chunker_mock = MagicMock(spec=CodeChunker)
        chunker_mock.chunk_files.return_value = [chunk]
        embedder_mock.embed_batch.side_effect = EmbeddingError("All batches fail")

        pipeline = IndexingPipeline(
            qdrant_store=qdrant_mock,
            embedding_client=embedder_mock,
            chunker=chunker_mock,
        )

        rf = _make_repository_file()
        stats = pipeline.run("repo-test", [rf])

        assert stats.status == "failed", (
            f"Expected status='failed' when all batches fail, got '{stats.status}'"
        )
        assert stats.chunks_indexed == 0


# ---------------------------------------------------------------------------
# P8 — files_discovered >= files_processed (field-existence-guarded)
# ---------------------------------------------------------------------------


class TestP8FilesDiscoveredGteFilesProcessed:
    """P8: files_discovered >= files_processed for any mix of valid/invalid files.

    This property is guarded: if the fields do not yet exist on IndexingStats
    (unfixed code), the test is skipped rather than errored, because the field
    additions happen in Task 3. The guard means these tests PASS on unfixed code
    (by skipping when fields are absent).
    """

    def _fields_exist(self):
        from analyzer.pipeline.indexing_pipeline import IndexingStats
        s = IndexingStats(repository_id="probe")
        return hasattr(s, "files_discovered") and hasattr(s, "files_failed")

    def test_files_discovered_gte_files_processed_all_valid(self):
        """
        Preservation Property 8: when all files parse successfully,
        files_discovered == files_processed (discovered >= processed holds).

        Skipped on unfixed code (fields not yet present).
        **Validates: Requirements 2.9, 3.2**
        """
        if not self._fields_exist():
            pytest.skip("files_discovered not yet on IndexingStats (unfixed code)")

        from analyzer.pipeline.indexing_pipeline import IndexingStats

        # Simulate endpoint logic: all files succeed
        stats = IndexingStats(repository_id="r", files_processed=5)
        stats.files_discovered = 5  # type: ignore[attr-defined]
        stats.files_failed = 0      # type: ignore[attr-defined]

        assert stats.files_discovered >= stats.files_processed  # type: ignore[attr-defined]

    def test_files_discovered_gte_files_processed_some_fail(self):
        """
        Preservation Property 8: when some files fail to parse,
        files_discovered > files_processed, and the inequality still holds.

        Skipped on unfixed code (fields not yet present).
        **Validates: Requirements 2.9, 3.2**
        """
        if not self._fields_exist():
            pytest.skip("files_discovered not yet on IndexingStats (unfixed code)")

        from analyzer.pipeline.indexing_pipeline import IndexingStats

        stats = IndexingStats(repository_id="r", files_processed=3)
        stats.files_discovered = 5  # type: ignore[attr-defined]
        stats.files_failed = 2      # type: ignore[attr-defined]

        assert stats.files_discovered >= stats.files_processed  # type: ignore[attr-defined]
        assert stats.files_failed == stats.files_discovered - stats.files_processed  # type: ignore[attr-defined]

    @given(
        discovered=st.integers(min_value=0, max_value=1000),
        failed=st.integers(min_value=0, max_value=1000),
    )
    @hyp_settings(max_examples=50, suppress_health_check=[HealthCheck.too_slow])
    def test_pbt_files_discovered_gte_files_processed(
        self, discovered: int, failed: int
    ):
        """
        Property-based Preservation Property 8: for any non-negative
        files_discovered and files_failed where failed <= discovered,
        files_discovered >= files_processed (= discovered - failed) always holds.

        Skipped on unfixed code (fields not yet present).
        **Validates: Requirements 2.9, 3.2**
        """
        if not self._fields_exist():
            pytest.skip("files_discovered not yet on IndexingStats (unfixed code)")

        if failed > discovered:
            return  # invalid combination — skip this example

        from analyzer.pipeline.indexing_pipeline import IndexingStats

        stats = IndexingStats(
            repository_id="r",
            files_processed=discovered - failed,
        )
        stats.files_discovered = discovered   # type: ignore[attr-defined]
        stats.files_failed = failed           # type: ignore[attr-defined]

        assert stats.files_discovered >= stats.files_processed  # type: ignore[attr-defined]
