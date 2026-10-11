"""
Unit tests for analyzer.rag.explanation_service.ExplanationService.

No real Neo4j, Qdrant, or OpenRouter connection needed.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from analyzer.llm.client import LLMConfigError, LLMError
from analyzer.llm.prompt_builder import PromptBuilder
from analyzer.rag.explanation_service import (
    EntityNotFoundError,
    ExplanationResult,
    ExplanationService,
    SourceReference,
)
from analyzer.retrieval.graph_retriever import CodeContext, GraphEntity
from analyzer.retrieval.hybrid_retriever import HybridSearchResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_entity(eid="e1", label="Function", name="calculate", file_path="calc.py"):
    return GraphEntity(
        id=eid, label=label,
        properties={"name": name, "file_path": file_path},
    )


def _make_context(entity: GraphEntity = None) -> CodeContext:
    ctx = CodeContext()
    ctx.entity = entity
    return ctx


def _make_chunk(eid="e1", name="calculate", score=0.9):
    return HybridSearchResult(
        entity_id=eid, entity_name=name,
        file_path="calc.py", entity_type="Function",
        language="python", score=score,
        vector_payload={"content": "def calculate(): pass"},
    )


def _make_service(
    graph_context: CodeContext = None,
    semantic_chunks=None,
    llm_response: str = "Test explanation",
    graph_raises=None,
    semantic_raises=None,
    llm_raises=None,
) -> ExplanationService:
    graph_retriever = MagicMock()
    hybrid_retriever = MagicMock()
    llm_client = MagicMock()
    prompt_builder = MagicMock()

    if graph_raises:
        graph_retriever.get_code_context.side_effect = graph_raises
    else:
        graph_retriever.get_code_context.return_value = (
            graph_context if graph_context is not None else _make_context(_make_entity())
        )

    if semantic_raises:
        hybrid_retriever.search.side_effect = semantic_raises
    else:
        hybrid_retriever.search.return_value = semantic_chunks or []

    if llm_raises:
        llm_client.complete.side_effect = llm_raises
    else:
        llm_client.complete.return_value = llm_response

    llm_client._config = MagicMock()
    llm_client._config.model = "openai/gpt-4o-mini"

    prompt_builder.build.return_value = ("system prompt", "user prompt")

    return ExplanationService(graph_retriever, hybrid_retriever, llm_client, prompt_builder)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestExplanationServiceSuccess:
    def test_returns_explanation_result(self):
        svc = _make_service()
        result = svc.explain("e1")
        assert isinstance(result, ExplanationResult)

    def test_explanation_text_from_llm(self):
        svc = _make_service(llm_response="This function calculates values.")
        result = svc.explain("e1")
        assert result.explanation == "This function calculates values."

    def test_entity_id_preserved(self):
        svc = _make_service()
        result = svc.explain("e1")
        assert result.entity_id == "e1"

    def test_entity_name_from_graph(self):
        entity = _make_entity(name="processPayment")
        ctx = _make_context(entity)
        svc = _make_service(graph_context=ctx)
        result = svc.explain("e1")
        assert result.entity_name == "processPayment"

    def test_entity_type_from_graph(self):
        entity = _make_entity(label="Method")
        ctx = _make_context(entity)
        svc = _make_service(graph_context=ctx)
        result = svc.explain("e1")
        assert result.entity_type == "Method"

    def test_graph_source_added(self):
        svc = _make_service()
        result = svc.explain("e1")
        graph_sources = [s for s in result.sources if s.source == "graph"]
        assert len(graph_sources) == 1

    def test_semantic_sources_added(self):
        chunks = [_make_chunk("c1"), _make_chunk("c2")]
        svc = _make_service(semantic_chunks=chunks)
        result = svc.explain("e1")
        vector_sources = [s for s in result.sources if s.source == "vector"]
        assert len(vector_sources) == 2

    def test_grounded_true_when_evidence_found(self):
        svc = _make_service()
        result = svc.explain("e1")
        assert result.grounded is True

    def test_model_name_included(self):
        svc = _make_service()
        result = svc.explain("e1")
        assert result.model == "openai/gpt-4o-mini"

    def test_query_preserved_in_result(self):
        svc = _make_service()
        result = svc.explain("e1", query="Why does this exist?")
        assert "Why does this exist?" in result.query

    def test_default_query_generated_when_empty(self):
        svc = _make_service()
        result = svc.explain("e1", query="")
        # Should have a non-empty query
        assert result.query


class TestExplanationServiceEntityNotFound:
    def test_raises_entity_not_found_when_entity_none(self):
        ctx = _make_context(entity=None)  # no entity
        svc = _make_service(graph_context=ctx)
        with pytest.raises(EntityNotFoundError):
            svc.explain("missing-id")

    def test_entity_not_found_message_includes_id(self):
        ctx = _make_context(entity=None)
        svc = _make_service(graph_context=ctx)
        with pytest.raises(EntityNotFoundError) as exc_info:
            svc.explain("missing-entity-id")
        assert "missing-entity-id" in str(exc_info.value)


class TestExplanationServiceDegradedMode:
    def test_graph_connection_error_does_not_raise(self):
        """Connection errors (not EntityNotFoundError) should degrade gracefully."""
        svc = _make_service(graph_raises=ConnectionError("Neo4j down"))
        # Should not raise — just warn and continue
        result = svc.explain("e1")
        assert isinstance(result, ExplanationResult)

    def test_semantic_error_does_not_raise(self):
        """Qdrant errors should degrade gracefully."""
        svc = _make_service(semantic_raises=Exception("Qdrant timeout"))
        result = svc.explain("e1")
        assert isinstance(result, ExplanationResult)

    def test_no_sources_when_both_fail(self):
        svc = _make_service(
            graph_raises=ConnectionError("Neo4j down"),
            semantic_raises=Exception("Qdrant down"),
        )
        result = svc.explain("e1")
        assert result.sources == []
        assert result.grounded is False


class TestExplanationServiceLLMErrors:
    def test_llm_config_error_propagated(self):
        svc = _make_service(llm_raises=LLMConfigError("no key"))
        with pytest.raises(LLMConfigError):
            svc.explain("e1")

    def test_llm_error_propagated(self):
        svc = _make_service(llm_raises=LLMError("timeout"))
        with pytest.raises(LLMError):
            svc.explain("e1")


class TestExplanationServicePromptBuilding:
    def test_prompt_builder_called_with_question(self):
        graph_retriever = MagicMock()
        hybrid_retriever = MagicMock()
        llm_client = MagicMock()
        prompt_builder = MagicMock()

        entity = _make_entity()
        ctx = _make_context(entity)
        graph_retriever.get_code_context.return_value = ctx
        hybrid_retriever.search.return_value = []
        llm_client.complete.return_value = "answer"
        llm_client._config.model = "model"
        prompt_builder.build.return_value = ("sys", "usr")

        svc = ExplanationService(graph_retriever, hybrid_retriever, llm_client, prompt_builder)
        svc.explain("e1", query="What is this?")

        prompt_builder.build.assert_called_once()
        call_kwargs = prompt_builder.build.call_args
        # question is the first positional arg or 'question' keyword
        args = call_kwargs[0] if call_kwargs[0] else []
        kwargs = call_kwargs[1] if call_kwargs[1] else {}
        question_value = args[0] if args else kwargs.get("question", "")
        assert "What is this?" in question_value

    def test_search_uses_entity_name_as_fallback_query(self):
        graph_retriever = MagicMock()
        hybrid_retriever = MagicMock()
        llm_client = MagicMock()
        prompt_builder = MagicMock()

        entity = _make_entity(name="calculate_tax")
        ctx = _make_context(entity)
        graph_retriever.get_code_context.return_value = ctx
        hybrid_retriever.search.return_value = []
        llm_client.complete.return_value = "ans"
        llm_client._config.model = "m"
        prompt_builder.build.return_value = ("s", "u")

        svc = ExplanationService(graph_retriever, hybrid_retriever, llm_client, prompt_builder)
        svc.explain("e1", query="")  # no explicit query

        # The hybrid search should have used "calculate_tax" as the query
        call_args = hybrid_retriever.search.call_args
        search_query = call_args[1].get("query") or call_args[0][0]
        assert "calculate_tax" in search_query


class TestExplanationServiceContext:
    def test_context_field_populated_with_graph_context(self):
        """Test that the context field stores the CodeContext from graph retrieval."""
        entity = _make_entity(name="test_function")
        ctx = _make_context(entity)
        svc = _make_service(graph_context=ctx)
        result = svc.explain("e1")
        
        assert result.context is not None
        assert result.context == ctx
        assert result.context.entity == entity

    def test_context_field_none_when_graph_fails(self):
        """Test that context is None when graph retrieval fails."""
        svc = _make_service(graph_raises=ConnectionError("Neo4j down"))
        result = svc.explain("e1")
        
        assert result.context is None
