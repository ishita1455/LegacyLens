"""
Unit tests for the semantic search API endpoint (GET /search/semantic).

GraphRetriever, QdrantStore, EmbeddingClient, and HybridRetriever are all
mocked — no real databases or APIs required.

Tests verify:
- 200 response with correct structure
- 503 when hybrid retriever raises
- query parameter validation (min_length, limit bounds, depth bounds)
- correct parameters forwarded to HybridRetriever
- response schema structure
- original graph/search endpoints still work (regression)
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.retrieval.graph_retriever import CodeContext, GraphEntity
from analyzer.retrieval.hybrid_retriever import HybridRetriever, HybridSearchResult
from analyzer.vectorstore.qdrant_store import QdrantError
from analyzer.embeddings.client import EmbeddingError
from backend.dependencies import (
    get_graph_retriever,
    get_hybrid_retriever,
    get_neo4j_client,
)
from backend.main import app


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_entity(eid="e1", label="Function", name="calc"):
    return GraphEntity(id=eid, label=label, properties={
        "name": name, "file_path": "/repo/utils.py", "start_line": 0, "end_line": 5,
    })


def _make_hybrid_result(
    entity_id="e1", name="calc", score=0.9, entity_type="function",
    include_context=False,
):
    ctx = CodeContext(entity=_make_entity(entity_id)) if include_context else None
    return HybridSearchResult(
        entity_id=entity_id,
        entity_name=name,
        file_path="/repo/utils.py",
        entity_type=entity_type,
        language="python",
        score=score,
        context=ctx,
    )


def _client_with_hybrid(hybrid_mock: MagicMock) -> TestClient:
    app.dependency_overrides[get_hybrid_retriever] = lambda: hybrid_mock
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()
    tc = TestClient(app)
    return tc


# ---------------------------------------------------------------------------
# Basic semantic search
# ---------------------------------------------------------------------------

class TestSemanticSearch:
    def setup_method(self):
        app.dependency_overrides.clear()

    def teardown_method(self):
        app.dependency_overrides.clear()

    def test_semantic_search_200(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = [_make_hybrid_result()]
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=calculate+tax")
        assert r.status_code == 200

    def test_semantic_search_response_schema(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = [_make_hybrid_result("e1", "calc", 0.9)]
        c = _client_with_hybrid(mock_hybrid)
        data = c.get("/search/semantic?q=calc").json()
        assert "query" in data
        assert "items" in data
        assert "count" in data
        assert data["query"] == "calc"
        assert data["count"] == 1

    def test_semantic_search_item_fields(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = [_make_hybrid_result("e1", "calc", 0.85)]
        c = _client_with_hybrid(mock_hybrid)
        item = c.get("/search/semantic?q=calc").json()["items"][0]
        assert item["entity_id"] == "e1"
        assert item["entity_name"] == "calc"
        assert item["score"] == 0.85
        assert item["entity_type"] == "function"

    def test_semantic_search_empty_results(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = []
        c = _client_with_hybrid(mock_hybrid)
        data = c.get("/search/semantic?q=nothing").json()
        assert data["count"] == 0
        assert data["items"] == []

    def test_semantic_search_with_context(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = [_make_hybrid_result(include_context=True)]
        c = _client_with_hybrid(mock_hybrid)
        item = c.get("/search/semantic?q=calc").json()["items"][0]
        assert item["context"] is not None
        assert item["context"]["entity"] is not None

    def test_semantic_search_no_context(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = [_make_hybrid_result(include_context=False)]
        c = _client_with_hybrid(mock_hybrid)
        item = c.get("/search/semantic?q=calc").json()["items"][0]
        assert item["context"] is None


# ---------------------------------------------------------------------------
# Parameter forwarding
# ---------------------------------------------------------------------------

class TestSemanticSearchParameters:
    def setup_method(self):
        app.dependency_overrides.clear()

    def teardown_method(self):
        app.dependency_overrides.clear()

    def test_query_forwarded_to_retriever(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = []
        c = _client_with_hybrid(mock_hybrid)
        c.get("/search/semantic?q=my+query")
        mock_hybrid.search.assert_called_once()
        assert mock_hybrid.search.call_args[1]["query"] == "my+query" or \
               "my query" in mock_hybrid.search.call_args[0] or \
               mock_hybrid.search.call_args[1].get("query") in ("my+query", "my query")

    def test_limit_forwarded(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = []
        c = _client_with_hybrid(mock_hybrid)
        c.get("/search/semantic?q=test&limit=5")
        assert mock_hybrid.search.call_args[1].get("limit") == 5

    def test_depth_forwarded(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = []
        c = _client_with_hybrid(mock_hybrid)
        c.get("/search/semantic?q=test&depth=3")
        assert mock_hybrid.search.call_args[1].get("graph_depth") == 3

    def test_repository_id_forwarded(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = []
        c = _client_with_hybrid(mock_hybrid)
        c.get("/search/semantic?q=test&repository_id=repo123")
        assert mock_hybrid.search.call_args[1].get("repository_id") == "repo123"


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

class TestSemanticSearchValidation:
    def setup_method(self):
        app.dependency_overrides.clear()

    def teardown_method(self):
        app.dependency_overrides.clear()

    def test_empty_query_rejected(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=")
        assert r.status_code == 422

    def test_missing_query_rejected(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic")
        assert r.status_code == 422

    def test_limit_too_large_rejected(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=test&limit=51")
        assert r.status_code == 422

    def test_limit_zero_rejected(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=test&limit=0")
        assert r.status_code == 422

    def test_depth_too_large_rejected(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=test&depth=6")
        assert r.status_code == 422

    def test_depth_zero_rejected(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=test&depth=0")
        assert r.status_code == 422

    def test_limit_50_is_valid(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = []
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=test&limit=50")
        assert r.status_code == 200

    def test_depth_5_is_valid(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.return_value = []
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=test&depth=5")
        assert r.status_code == 200


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------

class TestSemanticSearchErrors:
    def setup_method(self):
        app.dependency_overrides.clear()

    def teardown_method(self):
        app.dependency_overrides.clear()

    def test_503_when_embedding_error(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.side_effect = EmbeddingError("API key missing")
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=test")
        assert r.status_code == 503

    def test_503_when_qdrant_error(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.side_effect = QdrantError("connection refused")
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=test")
        assert r.status_code == 503

    def test_503_detail_does_not_expose_stack_trace(self):
        mock_hybrid = MagicMock(spec=HybridRetriever)
        mock_hybrid.search.side_effect = QdrantError("some internal error")
        c = _client_with_hybrid(mock_hybrid)
        r = c.get("/search/semantic?q=test")
        body = r.json()
        assert "Traceback" not in body.get("detail", "")

    def test_503_when_not_configured(self):
        """When get_hybrid_retriever raises 503, endpoint returns 503."""
        from fastapi import HTTPException, status
        app.dependency_overrides.clear()
        app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
        app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()
        app.dependency_overrides[get_hybrid_retriever] = lambda: (_ for _ in ()).throw(
            HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="not configured",
            )
        )

        c = TestClient(app, raise_server_exceptions=False)
        r = c.get("/search/semantic?q=test")
        assert r.status_code == 503


# ---------------------------------------------------------------------------
# Regression — existing endpoints still work
# ---------------------------------------------------------------------------

class TestRegressionExistingEndpoints:
    def setup_method(self):
        app.dependency_overrides.clear()

    def teardown_method(self):
        app.dependency_overrides.clear()

    def test_health_still_works(self):
        mock_retriever = MagicMock()
        app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
        app.dependency_overrides[get_graph_retriever] = lambda: mock_retriever
        c = TestClient(app)
        r = c.get("/health")
        assert r.status_code == 200

    def test_search_entities_still_works(self):
        mock_retriever = MagicMock()
        mock_retriever.search_code_entities.return_value = []
        app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
        app.dependency_overrides[get_graph_retriever] = lambda: mock_retriever
        c = TestClient(app)
        r = c.get("/search/entities?q=calc")
        assert r.status_code == 200

    def test_search_name_still_works(self):
        mock_retriever = MagicMock()
        mock_retriever.find_entities_by_name.return_value = []
        app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
        app.dependency_overrides[get_graph_retriever] = lambda: mock_retriever
        c = TestClient(app)
        r = c.get("/search/name/calculate")
        assert r.status_code == 200
