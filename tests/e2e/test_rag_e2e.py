"""
tests/e2e/test_rag_e2e.py
=========================
E2E tests for the LegacyLens RAG / explain endpoint.

Test inventory (4 tests):
 1. test_explain_503_when_no_openrouter_key  (@backend_available)
 2. test_explain_404_for_unknown_entity      (@neo4j_available)
 3. test_explain_503_body_no_credential_leak (@backend_available)
 4. test_full_llm_explanation_returns_required_fields  (@full_stack_with_llm)

Requirements: 13.1, 13.2, 13.3, 13.4, 13.5
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# ---------------------------------------------------------------------------
# Ensure project root is on sys.path
# ---------------------------------------------------------------------------

_HERE = Path(__file__).resolve()
_ROOT = _HERE.parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# ---------------------------------------------------------------------------
# Skip guards and path constants from conftest
# ---------------------------------------------------------------------------

from tests.e2e.conftest import (
    SAMPLE_REPO_STR,
    backend_available,
    cleanup_repo,
    full_stack_with_llm,
    neo4j_available,
)

# ---------------------------------------------------------------------------
# App and dependency imports
# ---------------------------------------------------------------------------

from fastapi.testclient import TestClient

from analyzer.llm.client import LLMConfigError
from analyzer.rag.explanation_service import EntityNotFoundError, ExplanationService
from backend.dependencies import (
    get_embedding_client,
    get_explanation_service,
    get_graph_retriever,
    get_indexing_pipeline,
    get_llm_client,
    get_neo4j_client,
    get_qdrant_store,
)
from backend.main import app

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _clear_overrides() -> None:
    """Remove all FastAPI dependency overrides and the in-memory status store."""
    app.dependency_overrides.clear()
    # Also clear the router's status store if it exists
    try:
        from backend.routers import repositories as repo_router
        repo_router._STATUS_STORE.clear()
    except Exception:
        pass


def _get_neo4j_client():
    """Return a live Neo4jClient from environment variables."""
    from analyzer.graph.neo4j_client import Neo4jClient

    return Neo4jClient(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        username=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
    )


# ---------------------------------------------------------------------------
# Test 1: POST /explain/{id} returns 503 when OPENROUTER_API_KEY is absent
# ---------------------------------------------------------------------------


@backend_available
def test_explain_503_when_no_openrouter_key():
    """POST /explain/{id} returns HTTP 503 with a non-empty detail when
    OPENROUTER_API_KEY is not configured.

    Uses dependency_overrides to inject a stub get_llm_client that raises
    HTTPException 503, exactly as the real get_llm_client does when
    settings.llm_configured is False.

    Validates: Requirements 13.1, 13.3
    """
    from fastapi import HTTPException, status

    def _stub_no_llm():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM service is not configured. Set OPENROUTER_API_KEY.",
        )

    # We also need to stub Neo4j / Qdrant so their absence doesn't cause
    # a different 503 before we reach the LLM check.
    mock_neo4j = MagicMock()
    mock_retriever = MagicMock()
    mock_retriever.get_repository.return_value = None
    mock_retriever._client = mock_neo4j

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: mock_neo4j
        app.dependency_overrides[get_graph_retriever] = lambda: mock_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
        app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
        app.dependency_overrides[get_llm_client] = _stub_no_llm

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post("/explain/some_entity_id", json={})

        assert response.status_code == 503, (
            f"Expected 503, got {response.status_code}. Body: {response.text}"
        )
        body = response.json()
        assert body.get("detail"), (
            f"503 response must have a non-empty 'detail'. Got: {body}"
        )

    finally:
        _clear_overrides()


# ---------------------------------------------------------------------------
# Test 2: POST /explain/nonexistent_entity_id returns 404
# ---------------------------------------------------------------------------


@neo4j_available
def test_explain_404_for_unknown_entity():
    """POST /explain/nonexistent_entity_id returns HTTP 404.

    Uses a real Neo4j connection. The entity does not exist in the graph,
    so ExplanationService.explain() raises EntityNotFoundError → 404.

    Validates: Requirements 13.2
    """
    neo4j_client = _get_neo4j_client()
    neo4j_client.connect()

    from analyzer.retrieval.graph_retriever import GraphRetriever
    from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig
    from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore

    real_retriever = GraphRetriever(neo4j_client)

    # Stub out the LLM client — should never reach it since entity lookup
    # will fail first; but we need it to satisfy the dependency chain.
    mock_llm = MagicMock()
    mock_llm.complete.side_effect = LLMConfigError("should not be called")

    # Stub Qdrant and embeddings — hybrid retrieval will degrade gracefully
    # if Qdrant is unavailable, but we don't want a 503 before the 404.
    mock_qdrant = MagicMock()
    mock_qdrant.search.return_value = []
    mock_embedder = MagicMock()
    mock_embedder.embed.return_value = [0.0] * 1536

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: mock_qdrant
        app.dependency_overrides[get_embedding_client] = lambda: mock_embedder
        app.dependency_overrides[get_llm_client] = lambda: mock_llm

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/explain/nonexistent_entity_id_rag_e2e_xyz",
            json={},
        )

        assert response.status_code == 404, (
            f"Expected 404, got {response.status_code}. Body: {response.text}"
        )

    finally:
        _clear_overrides()
        neo4j_client.close()


# ---------------------------------------------------------------------------
# Test 3: 503 response body must not contain any credential values
# ---------------------------------------------------------------------------


@backend_available
def test_explain_503_body_no_credential_leak():
    """A 503 from the explain endpoint must not expose credentials.

    Sets recognisable sentinel values for all three secret variables, then
    triggers a 503 via the no-LLM-key path, and asserts none of the sentinels
    appear in the response body.

    Validates: Requirements 13.5, 20.1, 20.2, 20.3
    """
    from fastapi import HTTPException, status

    # Use unique, recognisable sentinel values for each credential
    sentinel_neo4j_password = "rag-sentinel-neo4j-pass-9876"
    sentinel_embedding_key = "sk-rag-sentinel-embed-key-5432"
    sentinel_openrouter_key = "sk-rag-sentinel-or-key-1111"
    sentinel_qdrant_key = "rag-sentinel-qdrant-key-4242"

    def _stub_no_llm():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "LLM service is not configured. "
                "Set OPENROUTER_API_KEY and OPENROUTER_MODEL."
            ),
        )

    mock_neo4j = MagicMock()
    mock_retriever = MagicMock()
    mock_retriever._client = mock_neo4j

    saved = {}
    try:
        # Inject sentinel values into environment so any accidental logging
        # or serialisation would capture them.
        for key, val in [
            ("NEO4J_PASSWORD", sentinel_neo4j_password),
            ("EMBEDDING_API_KEY", sentinel_embedding_key),
            ("OPENROUTER_API_KEY", sentinel_openrouter_key),
            ("QDRANT_API_KEY", sentinel_qdrant_key),
        ]:
            saved[key] = os.environ.get(key)
            os.environ[key] = val

        app.dependency_overrides[get_neo4j_client] = lambda: mock_neo4j
        app.dependency_overrides[get_graph_retriever] = lambda: mock_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: MagicMock()
        app.dependency_overrides[get_embedding_client] = lambda: MagicMock()
        app.dependency_overrides[get_llm_client] = _stub_no_llm

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post("/explain/some_entity_id", json={})

        assert response.status_code == 503, (
            f"Expected 503, got {response.status_code}. Body: {response.text}"
        )

        response_text = response.text

        # None of the sentinel credential values may appear in the response
        for sentinel_name, sentinel_val in [
            ("NEO4J_PASSWORD", sentinel_neo4j_password),
            ("EMBEDDING_API_KEY", sentinel_embedding_key),
            ("OPENROUTER_API_KEY", sentinel_openrouter_key),
            ("QDRANT_API_KEY", sentinel_qdrant_key),
        ]:
            assert sentinel_val not in response_text, (
                f"Credential leak detected: {sentinel_name} value appeared in "
                f"the 503 response body.\nResponse: {response_text}"
            )

    finally:
        _clear_overrides()
        # Restore original env values
        for key, original_val in saved.items():
            if original_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = original_val


# ---------------------------------------------------------------------------
# Test 4: Full LLM explanation returns required fields  (@full_stack_with_llm)
# ---------------------------------------------------------------------------


@full_stack_with_llm
def test_full_llm_explanation_returns_required_fields():
    """POST /explain/{entity_id} with a real indexed entity returns HTTP 200
    with a body containing 'explanation', 'entity_id', and 'sources'.

    Indexes SAMPLE_REPO end-to-end (Neo4j + Qdrant + embeddings), picks a
    valid entity_id from the graph, then calls the explain endpoint with the
    real LLM stack.

    Validates: Requirements 13.1, 13.4
    """
    from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig
    from analyzer.graph.neo4j_client import Neo4jClient
    from analyzer.pipeline.indexing_pipeline import IndexingPipeline
    from analyzer.retrieval.graph_retriever import GraphRetriever
    from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore

    repo_id = "e2e_rag_full_llm"

    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_pwd = os.environ.get("NEO4J_PASSWORD", "")
    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    embed_key = os.environ.get("EMBEDDING_API_KEY", "")
    embed_model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    embed_dim = int(os.environ.get("EMBEDDING_DIMENSION", "1536"))
    collection = f"legacylens_e2e_rag_full_llm"

    neo4j_client = Neo4jClient(uri=neo4j_uri, username=neo4j_user, password=neo4j_pwd)
    neo4j_client.connect()
    real_retriever = GraphRetriever(neo4j_client)

    qdrant_cfg = QdrantConfig(url=qdrant_url, collection_name=collection, vector_size=embed_dim)
    real_qdrant = QdrantStore(qdrant_cfg)

    embed_cfg = EmbeddingConfig(api_key=embed_key, model=embed_model, dimension=embed_dim)
    real_embedder = EmbeddingClient(embed_cfg)
    real_pipeline = IndexingPipeline(qdrant_store=real_qdrant, embedding_client=real_embedder)

    entity_id: str | None = None

    try:
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: real_qdrant
        app.dependency_overrides[get_embedding_client] = lambda: real_embedder
        app.dependency_overrides[get_indexing_pipeline] = lambda: real_pipeline

        tc = TestClient(app, raise_server_exceptions=False)

        # Step 1: index the sample repository
        index_resp = tc.post(
            f"/repositories/{repo_id}/index",
            json={"repository_path": SAMPLE_REPO_STR},
        )
        assert index_resp.status_code == 200, (
            f"Indexing failed: {index_resp.text}"
        )

        # Step 2: pick a valid entity from the graph
        entities_resp = tc.get(
            "/graph/entities",
            params={"repository_id": repo_id},
        )
        assert entities_resp.status_code == 200, entities_resp.text
        items = entities_resp.json().get("items", [])
        assert items, "No entities found after indexing — cannot call explain"

        entity_id = items[0]["id"]

        # Step 3: clear dependency overrides so the real LLM client is used
        # (get_explanation_service will rebuild with the real get_llm_client)
        _clear_overrides()

        # Re-apply only the service overrides we still need (not LLM — let it
        # use the real one from environment)
        app.dependency_overrides[get_neo4j_client] = lambda: neo4j_client
        app.dependency_overrides[get_graph_retriever] = lambda: real_retriever
        app.dependency_overrides[get_qdrant_store] = lambda: real_qdrant
        app.dependency_overrides[get_embedding_client] = lambda: real_embedder

        tc2 = TestClient(app, raise_server_exceptions=False)
        explain_resp = tc2.post(f"/explain/{entity_id}", json={})

        assert explain_resp.status_code == 200, (
            f"Expected 200, got {explain_resp.status_code}. Body: {explain_resp.text}"
        )

        body = explain_resp.json()

        # All three required fields must be present
        for required_field in ("explanation", "entity_id", "sources"):
            assert required_field in body, (
                f"Required field '{required_field}' missing from explain response. "
                f"Got keys: {list(body.keys())}"
            )

        assert body["explanation"], "explanation field must be non-empty"
        assert body["entity_id"] == entity_id, (
            f"entity_id mismatch: expected {entity_id!r}, got {body['entity_id']!r}"
        )
        assert isinstance(body["sources"], list), (
            f"sources must be a list, got {type(body['sources'])}"
        )

    finally:
        _clear_overrides()
        cleanup_repo(neo4j_client, repo_id)
        try:
            real_qdrant._get_client().delete_collection(collection)
        except Exception:
            pass
        neo4j_client.close()
