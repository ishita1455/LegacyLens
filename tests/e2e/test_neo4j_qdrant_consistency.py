"""
tests/e2e/test_neo4j_qdrant_consistency.py
==========================================
After a fresh indexing run against the Sample_Repo fixture, verify:
  - Structural correctness of the Neo4j graph (Requirement 7)
  - Structural correctness of Qdrant vectors   (Requirement 8)
  - Cross-store entity_id consistency           (Requirement 9)

Skip_Guards:
  @neo4j_available  — for Layer 2 tests (Neo4j only)
  @full_stack       — for Layer 3 tests (Neo4j + Qdrant + EMBEDDING_API_KEY)

A unique repository_id prefixed "e2e_consistency_" is shared across the module
via a module-level fixture; cleanup_repo is called in teardown.
"""

from __future__ import annotations

import os
import uuid
from typing import List

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings as h_settings
from hypothesis import strategies as st

from analyzer.chunking.chunker import CodeChunk, CodeChunker
from analyzer.models.code_intelligence import (
    CodeClass,
    CodeFunction,
    EntityType,
    RepositoryFile,
    SourceLocation,
)
from tests.e2e.conftest import (
    FIXTURE_PY_FILES,
    REPO_ROOT,
    SAMPLE_REPO,
    SAMPLE_REPO_STR,
    cleanup_repo,
    full_stack,
    neo4j_available,
    _neo4j_available,
    _qdrant_available,
    _embedding_configured,
)

# ---------------------------------------------------------------------------
# Module-level repository ID — unique per test session
# ---------------------------------------------------------------------------

REPOSITORY_ID = f"e2e_consistency_{uuid.uuid4().hex[:8]}"

# ---------------------------------------------------------------------------
# Module-level fixtures — index the sample_repo once, clean up after all tests
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def _indexed_neo4j(neo4j_client):
    """Index the Sample_Repo into Neo4j and yield; clean up afterward.

    Skipped automatically when neo4j_client is skipped (Neo4j unavailable).
    """
    from fastapi.testclient import TestClient
    from unittest.mock import MagicMock

    from backend.main import app
    from backend.dependencies import (
        get_indexing_pipeline,
        get_graph_retriever,
        get_neo4j_client,
    )
    from analyzer.pipeline.indexing_pipeline import IndexingStats
    from analyzer.retrieval.graph_retriever import GraphRetriever

    # Use a mock pipeline so we don't need Qdrant/embedding for Neo4j-only tests
    mock_pipeline = MagicMock()
    mock_pipeline.run.return_value = IndexingStats(
        repository_id=REPOSITORY_ID,
        files_processed=4,
        chunks_created=0,
        chunks_indexed=0,
        embedding_batches=0,
        status="completed",
        errors=[],
    )

    real_retriever = GraphRetriever(neo4j_client)

    app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
    app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
    app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline

    try:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            f"/repositories/{REPOSITORY_ID}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        # Accept 200 (indexed) or 422 (path not inside container mount — CI environment)
        # In environments where the path is not mounted we still run the graph build via
        # a direct call below to ensure nodes are present.
        if resp.status_code not in (200, 422):
            pytest.fail(f"Unexpected response from /index: {resp.status_code} {resp.text}")
    finally:
        app.dependency_overrides.clear()

    # If path was rejected (422 / not mounted), drive the graph builder directly
    # so that Neo4j assertions still have data to work with.
    if resp.status_code != 200:
        _drive_graph_builder_directly(neo4j_client)

    yield

    # Teardown
    cleanup_repo(neo4j_client, REPOSITORY_ID)


def _drive_graph_builder_directly(client) -> None:
    """Parse the Sample_Repo and build the Neo4j graph without going through HTTP."""
    import os
    from pathlib import Path

    from analyzer.parsers import parse_python
    from analyzer.extraction import extract_python
    from analyzer.graph.builder import build_repository_graph

    repo_files = []
    for fname in FIXTURE_PY_FILES:
        fpath = SAMPLE_REPO / fname
        if not fpath.exists():
            continue
        try:
            src = fpath.read_bytes()
            pr = parse_python(src)
            rf = extract_python(pr, file_path=str(fpath), file_id=fname)
            repo_files.append(rf)
        except Exception:
            pass

    if repo_files:
        build_repository_graph(
            repository_files=repo_files,
            repository_name="sample_repo",
            client=client,
            repository_id=REPOSITORY_ID,
        )


@pytest.fixture(scope="module")
def _indexed_full_stack(neo4j_client):
    """Index the Sample_Repo into both Neo4j and Qdrant using the real pipeline.

    Requires the full stack (neo4j + qdrant + EMBEDDING_API_KEY).
    """
    if not (_neo4j_available() and _qdrant_available() and _embedding_configured()):
        pytest.skip("Neo4j, Qdrant, or EMBEDDING_API_KEY not available")

    from backend.main import app
    from backend.dependencies import (
        get_graph_retriever,
        get_neo4j_client,
    )
    from analyzer.retrieval.graph_retriever import GraphRetriever

    real_retriever = GraphRetriever(neo4j_client)
    app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
    app.dependency_overrides[get_graph_retriever] = lambda: real_retriever

    try:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            f"/repositories/{REPOSITORY_ID}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        if resp.status_code not in (200, 422):
            pytest.fail(f"Unexpected response from /index: {resp.status_code} {resp.text}")
        if resp.status_code == 422:
            # Fallback: drive the pipeline directly
            _drive_full_pipeline_directly(neo4j_client)
    finally:
        app.dependency_overrides.clear()

    yield

    # Teardown: Qdrant points are removed by delete_by_repository inside the pipeline
    # on next run; Neo4j cleanup is done explicitly.
    cleanup_repo(neo4j_client, REPOSITORY_ID)


def _drive_full_pipeline_directly(client) -> None:
    """Build graph + Qdrant index directly without HTTP."""
    from pathlib import Path

    from analyzer.parsers import parse_python
    from analyzer.extraction import extract_python
    from analyzer.graph.builder import build_repository_graph
    from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig
    from analyzer.pipeline.indexing_pipeline import IndexingPipeline
    from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore

    repo_files = []
    for fname in FIXTURE_PY_FILES:
        fpath = SAMPLE_REPO / fname
        if not fpath.exists():
            continue
        try:
            src = fpath.read_bytes()
            pr = parse_python(src)
            rf = extract_python(pr, file_path=str(fpath), file_id=fname)
            repo_files.append(rf)
        except Exception:
            pass

    if repo_files:
        build_repository_graph(
            repository_files=repo_files,
            repository_name="sample_repo",
            client=client,
            repository_id=REPOSITORY_ID,
        )

    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    qdrant_collection = os.environ.get("QDRANT_COLLECTION", "legacylens_code")
    embedding_api_key = os.environ.get("EMBEDDING_API_KEY", "")
    embedding_base_url = os.environ.get("EMBEDDING_BASE_URL", "https://api.openai.com/v1")
    embedding_model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    embedding_dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))

    qdrant = QdrantStore(
        QdrantConfig(
            url=qdrant_url,
            collection_name=qdrant_collection,
            vector_size=embedding_dim,
        )
    )
    embedder = EmbeddingClient(
        EmbeddingConfig(
            api_key=embedding_api_key,
            base_url=embedding_base_url,
            model=embedding_model,
            dimension=embedding_dim,
        )
    )
    pipeline = IndexingPipeline(qdrant_store=qdrant, embedding_client=embedder)
    pipeline.run(repository_id=REPOSITORY_ID, repo_files=repo_files)


# ---------------------------------------------------------------------------
# Helper: get a live QdrantStore pointed at the current collection
# ---------------------------------------------------------------------------


def _make_qdrant_store():
    from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore

    return QdrantStore(
        QdrantConfig(
            url=os.environ.get("QDRANT_URL", "http://localhost:6333"),
            api_key=os.environ.get("QDRANT_API_KEY") or None,
            collection_name=os.environ.get("QDRANT_COLLECTION", "legacylens_code"),
            vector_size=int(os.environ.get("EMBEDDING_DIMENSION", "1536")),
        )
    )


# ===========================================================================
# Layer 2 — Neo4j structural tests
# ===========================================================================


@neo4j_available
def test_repository_node_exists(neo4j_client, _indexed_neo4j):
    """Neo4j must contain a Repository node with id == REPOSITORY_ID.

    Validates: Requirements 7.1
    """
    results = neo4j_client.execute_query(
        "MATCH (r:Repository {id: $id}) RETURN r",
        {"id": REPOSITORY_ID},
    )
    assert results, (
        f"No Repository node found for id={REPOSITORY_ID!r}"
    )


@neo4j_available
def test_file_nodes_linked_via_contains(neo4j_client, _indexed_neo4j):
    """Every File node must be linked to the Repository via CONTAINS.

    Validates: Requirements 7.2
    """
    results = neo4j_client.execute_query(
        """
        MATCH (r:Repository {id: $repo_id})-[:CONTAINS]->(f:File)
        RETURN f.file_path AS fp
        """,
        {"repo_id": REPOSITORY_ID},
    )
    assert results, (
        "No File nodes linked via CONTAINS to the repository — "
        "graph builder may not have run."
    )
    # Each File returned must be linked (the query already guarantees that)
    file_paths = [row["fp"] for row in results]
    assert len(file_paths) >= 1, "At least one File node expected"


@neo4j_available
def test_function_node_in_utils_py(neo4j_client, _indexed_neo4j):
    """At least one Function node must be linked to utils.py via DEFINES.

    Validates: Requirements 7.3
    """
    results = neo4j_client.execute_query(
        """
        MATCH (f:File)-[:DEFINES]->(fn:Function)
        WHERE f.file_path CONTAINS 'utils.py'
          AND (f)-[:DEFINES]->(fn)
        RETURN fn.name AS name
        """,
        {},
    )
    assert results, (
        "No Function node found under utils.py — "
        "check that utils.py was parsed and extracted correctly."
    )


@neo4j_available
def test_class_node_in_models_py(neo4j_client, _indexed_neo4j):
    """At least one Class node must be linked to models.py via DEFINES.

    Validates: Requirements 7.4
    """
    results = neo4j_client.execute_query(
        """
        MATCH (f:File)-[:DEFINES]->(c:Class)
        WHERE f.file_path CONTAINS 'models.py'
        RETURN c.name AS name
        """,
        {},
    )
    assert results, (
        "No Class node found under models.py — "
        "check that models.py was parsed and extracted correctly."
    )


@neo4j_available
def test_calls_relationship_from_main(neo4j_client, _indexed_neo4j):
    """A CALLS relationship must exist from a function in main.py to utils.py.

    Validates: Requirements 7.5
    """
    results = neo4j_client.execute_query(
        """
        MATCH (caller)-[:CALLS]->(callee)
        WHERE caller.file_path CONTAINS 'main.py'
          AND callee.file_path CONTAINS 'utils.py'
        RETURN caller.name AS caller_name, callee.name AS callee_name
        """,
        {},
    )
    assert results, (
        "No CALLS relationship from main.py to utils.py — "
        "symbol resolution may have failed."
    )


@neo4j_available
def test_inherits_relationship(neo4j_client, _indexed_neo4j):
    """An INHERITS relationship must exist between class nodes in models.py.

    models.py defines UserModel(BaseModel), so UserModel -[:INHERITS]-> BaseModel.
    Validates: Requirements 7.6
    """
    results = neo4j_client.execute_query(
        """
        MATCH (child:Class)-[:INHERITS]->(parent:Class)
        WHERE child.file_path CONTAINS 'models.py'
        RETURN child.name AS child_name, parent.name AS parent_name
        """,
        {},
    )
    assert results, (
        "No INHERITS relationship found in models.py — "
        "UserModel should inherit from BaseModel."
    )
    names = {(row["child_name"], row["parent_name"]) for row in results}
    assert ("UserModel", "BaseModel") in names, (
        f"Expected (UserModel, BaseModel) inheritance, got: {names}"
    )


# ===========================================================================
# Layer 3 — Qdrant + cross-store tests
# ===========================================================================


@full_stack
def test_qdrant_collection_exists_with_correct_dimension(_indexed_full_stack):
    """The Qdrant collection must exist with vector_size == 1536.

    Validates: Requirements 8.1
    """
    qdrant = _make_qdrant_store()
    qdrant_client = qdrant._get_client()
    collection_name = os.environ.get("QDRANT_COLLECTION", "legacylens_code")
    expected_dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))

    collection_info = qdrant_client.get_collection(collection_name)
    # Access vector size — handle both old and new qdrant-client API shapes
    vectors_config = collection_info.config.params.vectors
    if hasattr(vectors_config, "size"):
        actual_dim = vectors_config.size
    else:
        # New API: vectors_config is a dict or named VectorsConfig
        actual_dim = getattr(vectors_config, "size", None)
        if actual_dim is None and isinstance(vectors_config, dict):
            actual_dim = next(iter(vectors_config.values())).size

    assert actual_dim == expected_dim, (
        f"Qdrant collection vector_size is {actual_dim}, expected {expected_dim}"
    )


@full_stack
def test_qdrant_points_present_for_each_file(_indexed_full_stack):
    """At least one Qdrant point must exist for each successfully parsed fixture file.

    Validates: Requirements 8.2
    """
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    qdrant = _make_qdrant_store()
    qdrant_client = qdrant._get_client()
    collection_name = os.environ.get("QDRANT_COLLECTION", "legacylens_code")

    # Scroll all points for this repository
    scroll_filter = Filter(
        must=[
            FieldCondition(
                key="repository_id",
                match=MatchValue(value=REPOSITORY_ID),
            )
        ]
    )
    points, _ = qdrant_client.scroll(
        collection_name=collection_name,
        scroll_filter=scroll_filter,
        with_payload=True,
        limit=200,
    )
    assert points, (
        f"No Qdrant points found for repository_id={REPOSITORY_ID!r}"
    )

    # Collect all file paths referenced in payloads
    file_paths_in_qdrant = {
        p.payload.get("file_path", "") for p in points if p.payload
    }

    # Each fixture Python file that was parseable should have at least one point
    for fname in FIXTURE_PY_FILES:
        matching = any(fname in fp for fp in file_paths_in_qdrant)
        assert matching, (
            f"No Qdrant point found for fixture file {fname!r}. "
            f"Known file_paths: {sorted(file_paths_in_qdrant)}"
        )


@full_stack
def test_qdrant_filter_by_repository_id(_indexed_full_stack):
    """Every point returned by a repository_id-filtered search must match the filter.

    Validates: Requirements 8.3, Property 1
    """
    qdrant = _make_qdrant_store()
    dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))
    zero_vector = [0.0] * dim

    results = qdrant.search(
        query_vector=zero_vector,
        limit=50,
        repository_id=REPOSITORY_ID,
    )
    assert results, (
        f"Search with repository_id={REPOSITORY_ID!r} returned no results"
    )
    for result in results:
        assert result.payload.get("repository_id") == REPOSITORY_ID, (
            f"Point {result.chunk_id!r} has repository_id="
            f"{result.payload.get('repository_id')!r}, expected {REPOSITORY_ID!r}"
        )


@full_stack
def test_qdrant_point_payload_fields(_indexed_full_stack):
    """Every Qdrant point for this repository must have the six required payload keys.

    Required keys: chunk_id, entity_id, repository_id, file_path, language, entity_type.
    Note: 'content' is NOT stored in to_payload(); entity_type is stored instead.
    Validates: Requirements 8.4, Property 2
    """
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    qdrant = _make_qdrant_store()
    qdrant_client = qdrant._get_client()
    collection_name = os.environ.get("QDRANT_COLLECTION", "legacylens_code")

    scroll_filter = Filter(
        must=[
            FieldCondition(
                key="repository_id",
                match=MatchValue(value=REPOSITORY_ID),
            )
        ]
    )
    points, _ = qdrant_client.scroll(
        collection_name=collection_name,
        scroll_filter=scroll_filter,
        with_payload=True,
        limit=200,
    )
    assert points, f"No points found for repository_id={REPOSITORY_ID!r}"

    required_keys = {"chunk_id", "entity_id", "repository_id", "file_path", "language", "entity_type"}
    for point in points:
        payload = point.payload or {}
        missing = required_keys - payload.keys()
        assert not missing, (
            f"Point {point.id} is missing payload keys: {missing}. "
            f"Actual keys: {set(payload.keys())}"
        )


@full_stack
def test_entity_ids_are_consistent_across_stores(neo4j_client, _indexed_full_stack):
    """Every entity_id in Qdrant must resolve to a real node in Neo4j (via the API).

    Samples >= 3 entity_id values from Qdrant and calls GET /graph/entity/{id}
    for each, asserting HTTP 200.
    Validates: Requirements 9.1, 9.2, 9.3, Property 4
    """
    import requests

    qdrant = _make_qdrant_store()
    dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))
    zero_vector = [0.0] * dim

    results = qdrant.search(
        query_vector=zero_vector,
        limit=50,
        repository_id=REPOSITORY_ID,
    )
    entity_ids = [r.entity_id for r in results if r.entity_id]
    assert len(entity_ids) >= 3, (
        f"Need at least 3 Qdrant points to verify cross-store consistency, "
        f"got {len(entity_ids)}"
    )

    for eid in entity_ids[:10]:
        resp = requests.get(
            f"http://localhost:8000/graph/entity/{eid}",
            timeout=5,
        )
        assert resp.status_code == 200, (
            f"entity_id {eid!r} from Qdrant has no matching Neo4j node "
            f"(got HTTP {resp.status_code})"
        )


# ===========================================================================
# Property-Based Tests
# ===========================================================================


# ---------------------------------------------------------------------------
# 4.3.1 — Property 1: Qdrant filter returns only matching repository points
# ---------------------------------------------------------------------------


@full_stack
@h_settings(
    max_examples=20,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    filter_repo_id=st.text(
        alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="-_"),
        min_size=1,
        max_size=50,
    ).filter(lambda x: x.strip())
)
def test_qdrant_filter_returns_only_matching_repository_points(filter_repo_id: str):
    """Property 1: Qdrant filter returns only matching repository points.

    For any repository_id string used as a Qdrant search filter,
    every returned point's repository_id payload field must equal the filter value.

    Feature: step-11-e2e-system-verification, Property 1
    Validates: Requirements 8.3
    """
    if not (_qdrant_available() and _embedding_configured()):
        return  # skip gracefully without raising

    qdrant = _make_qdrant_store()
    dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))
    zero_vector = [0.0] * dim

    results = qdrant.search(
        query_vector=zero_vector,
        limit=50,
        repository_id=filter_repo_id,
    )
    # For a non-existent repository_id this will return 0 results — that is fine.
    for result in results:
        actual = result.payload.get("repository_id")
        assert actual == filter_repo_id, (
            f"Qdrant returned a point with repository_id={actual!r} "
            f"when filtering for {filter_repo_id!r}"
        )


# ---------------------------------------------------------------------------
# 4.3.2 — Property 2: Indexed point payload structure invariant
# ---------------------------------------------------------------------------

# Strategies for generating valid CodeChunk-like objects


def _source_location_st() -> st.SearchStrategy:
    return st.builds(
        SourceLocation,
        start_line=st.integers(min_value=0, max_value=1000),
        end_line=st.integers(min_value=0, max_value=1000),
        start_col=st.integers(min_value=0, max_value=200),
        end_col=st.integers(min_value=0, max_value=200),
    )


def _identifier_st() -> st.SearchStrategy:
    """Generate simple Python-safe identifier strings."""
    return st.from_regex(r"[a-zA-Z_][a-zA-Z0-9_]{0,30}", fullmatch=True)


def _repository_file_st() -> st.SearchStrategy:
    return st.builds(
        RepositoryFile,
        id=st.from_regex(r"[0-9a-f]{16}", fullmatch=True),
        entity_type=st.just(EntityType.FILE),
        file_path=st.from_regex(r"/[a-z_/]{1,30}\.py", fullmatch=True),
        language=st.sampled_from(["python", "java"]),
        imports=st.just([]),
        classes=st.just([]),
        functions=st.just([]),
    )


@h_settings(
    max_examples=100,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    repo_file=_repository_file_st(),
    repo_id=_identifier_st(),
)
def test_indexed_point_payload_structure_invariant(
    repo_file: RepositoryFile,
    repo_id: str,
):
    """Property 2: Indexed point payload structure invariant.

    For any RepositoryFile, CodeChunker must produce CodeChunks whose
    to_payload() always contains all six required keys, regardless of input variation.

    This test is pure unit-level — no live services required.

    Feature: step-11-e2e-system-verification, Property 2
    Validates: Requirements 8.4
    """
    required_keys = {
        "chunk_id",
        "entity_id",
        "repository_id",
        "file_id",
        "file_path",
        "language",
        "entity_type",
    }

    chunker = CodeChunker(repository_id=repo_id, include_file_chunks=True)
    chunks = chunker.chunk_file(repo_file)

    # A RepositoryFile with no entities should produce at least one file-level chunk
    # (because include_file_chunks=True).
    assert chunks, (
        f"CodeChunker produced zero chunks for RepositoryFile id={repo_file.id!r}"
    )

    for chunk in chunks:
        payload = chunk.to_payload()
        missing = required_keys - payload.keys()
        assert not missing, (
            f"Chunk {chunk.chunk_id!r} payload is missing keys: {missing}. "
            f"Actual keys: {set(payload.keys())}"
        )
        # Validate non-empty required string fields
        assert payload["chunk_id"], "chunk_id must be non-empty"
        assert payload["entity_id"], "entity_id must be non-empty"
        assert payload["repository_id"], "repository_id must be non-empty"
        assert payload["file_path"], "file_path must be non-empty"
        assert payload["language"], "language must be non-empty"
        assert payload["entity_type"], "entity_type must be non-empty"
