"""
Unit tests for analyzer/retrieval/hybrid_retriever.py.

GraphRetriever, QdrantStore, and EmbeddingClient are all mocked —
no real databases or APIs required.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.retrieval.graph_retriever import CodeContext, GraphEntity
from analyzer.retrieval.hybrid_retriever import HybridRetriever, HybridSearchResult
from analyzer.vectorstore.qdrant_store import VectorSearchResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_entity(eid="e1", label="Function", name="calc"):
    return GraphEntity(id=eid, label=label, properties={"name": name})


def _make_context(entity=None):
    if entity is None:
        entity = _make_entity()
    return CodeContext(entity=entity)


def _make_hit(entity_id="e1", score=0.9, name="calc", fp="/f.py", etype="function"):
    return VectorSearchResult(
        chunk_id=f"chunk_{entity_id}",
        entity_id=entity_id,
        score=score,
        payload={
            "entity_id": entity_id,
            "entity_name": name,
            "file_path": fp,
            "entity_type": etype,
            "language": "python",
        },
    )


def _make_retriever(hits=None, context=None, embed_vector=None):
    """Build a HybridRetriever with fully-mocked dependencies."""
    if hits is None:
        hits = []

    graph = MagicMock()
    qdrant = MagicMock()
    embedder = MagicMock()

    embedder.embed.return_value = embed_vector or [0.1, 0.2, 0.3]
    qdrant.search.return_value = hits

    if context is not None:
        graph.get_code_context.return_value = context
    else:
        graph.get_code_context.return_value = CodeContext()  # entity=None → no enrichment

    return HybridRetriever(
        graph_retriever=graph,
        qdrant_store=qdrant,
        embedding_client=embedder,
    ), graph, qdrant, embedder


# ---------------------------------------------------------------------------
# HybridSearchResult
# ---------------------------------------------------------------------------

class TestHybridSearchResult:
    def test_from_vector_result(self):
        hit = _make_hit("e1", 0.9, "calc", "/f.py", "function")
        result = HybridSearchResult.from_vector_result(hit)
        assert result.entity_id == "e1"
        assert result.score == 0.9
        assert result.entity_name == "calc"
        assert result.file_path == "/f.py"
        assert result.entity_type == "function"
        assert result.language == "python"
        assert result.context is None

    def test_from_vector_result_with_context(self):
        hit = _make_hit()
        ctx = _make_context()
        result = HybridSearchResult.from_vector_result(hit, context=ctx)
        assert result.context is ctx

    def test_vector_payload_preserved(self):
        hit = _make_hit("e1", 0.8)
        result = HybridSearchResult.from_vector_result(hit)
        assert result.vector_payload.get("entity_id") == "e1"


# ---------------------------------------------------------------------------
# HybridRetriever.search
# ---------------------------------------------------------------------------

class TestHybridRetrieverSearch:
    def test_search_embeds_query(self):
        retriever, _, _, embedder = _make_retriever(hits=[_make_hit()])
        retriever.search("find calculator")
        embedder.embed.assert_called_once_with("find calculator")

    def test_search_passes_vector_to_qdrant(self):
        vector = [0.5, 0.6, 0.7]
        retriever, _, qdrant, _ = _make_retriever(
            hits=[_make_hit()], embed_vector=vector
        )
        retriever.search("query")
        call_kwargs = qdrant.search.call_args[1]
        assert call_kwargs["query_vector"] == vector

    def test_search_passes_limit_to_qdrant(self):
        retriever, _, qdrant, _ = _make_retriever()
        retriever.search("q", limit=5)
        assert qdrant.search.call_args[1]["limit"] == 5

    def test_search_clamps_limit_min(self):
        retriever, _, qdrant, _ = _make_retriever()
        retriever.search("q", limit=0)
        assert qdrant.search.call_args[1]["limit"] == 1

    def test_search_clamps_limit_max(self):
        retriever, _, qdrant, _ = _make_retriever()
        retriever.search("q", limit=999)
        assert qdrant.search.call_args[1]["limit"] == 50

    def test_search_returns_hybrid_results(self):
        hits = [_make_hit("e1"), _make_hit("e2")]
        retriever, _, _, _ = _make_retriever(hits=hits)
        results = retriever.search("q")
        assert len(results) == 2
        assert all(isinstance(r, HybridSearchResult) for r in results)

    def test_search_enriches_with_graph_context(self):
        entity = _make_entity("e1")
        ctx = _make_context(entity)
        retriever, graph, _, _ = _make_retriever(
            hits=[_make_hit("e1")], context=ctx
        )
        results = retriever.search("q")
        assert results[0].context is ctx
        graph.get_code_context.assert_called_once_with("e1", max_depth=1)

    def test_search_skips_enrichment_when_context_entity_none(self):
        """When graph returns CodeContext with entity=None, context stays None."""
        retriever, _, _, _ = _make_retriever(
            hits=[_make_hit("e1")],
            context=CodeContext(),  # entity=None
        )
        results = retriever.search("q")
        assert results[0].context is None

    def test_search_graceful_on_graph_failure(self):
        """Graph enrichment failure should NOT abort the search — returns result without context."""
        retriever, graph, qdrant, _ = _make_retriever(hits=[_make_hit("e1")])
        graph.get_code_context.side_effect = RuntimeError("neo4j down")
        results = retriever.search("q")
        assert len(results) == 1
        assert results[0].context is None

    def test_search_no_enrichment_when_flag_false(self):
        retriever, graph, _, _ = _make_retriever(hits=[_make_hit("e1")])
        retriever._enrich = False
        retriever.search("q")
        graph.get_code_context.assert_not_called()

    def test_search_passes_repository_id_to_qdrant(self):
        retriever, _, qdrant, _ = _make_retriever()
        retriever.search("q", repository_id="repo1")
        assert qdrant.search.call_args[1]["repository_id"] == "repo1"

    def test_search_passes_graph_depth(self):
        entity = _make_entity("e1")
        ctx = _make_context(entity)
        retriever, graph, _, _ = _make_retriever(
            hits=[_make_hit("e1")], context=ctx
        )
        retriever.search("q", graph_depth=3)
        graph.get_code_context.assert_called_once_with("e1", max_depth=3)

    def test_search_empty_results(self):
        retriever, _, _, _ = _make_retriever(hits=[])
        results = retriever.search("q")
        assert results == []

    def test_search_propagates_embedding_error(self):
        retriever, _, _, embedder = _make_retriever()
        from analyzer.embeddings.client import EmbeddingError
        embedder.embed.side_effect = EmbeddingError("API down")
        with pytest.raises(EmbeddingError):
            retriever.search("q")


# ---------------------------------------------------------------------------
# HybridRetriever.search_without_graph
# ---------------------------------------------------------------------------

class TestSearchWithoutGraph:
    def test_search_without_graph_does_not_call_graph(self):
        retriever, graph, _, _ = _make_retriever(hits=[_make_hit()])
        retriever.search_without_graph("q")
        graph.get_code_context.assert_not_called()

    def test_search_without_graph_returns_results(self):
        retriever, _, _, _ = _make_retriever(hits=[_make_hit("e1")])
        results = retriever.search_without_graph("q")
        assert len(results) == 1
        assert results[0].entity_id == "e1"

    def test_search_without_graph_context_is_none(self):
        retriever, _, _, _ = _make_retriever(hits=[_make_hit()])
        results = retriever.search_without_graph("q")
        assert results[0].context is None
