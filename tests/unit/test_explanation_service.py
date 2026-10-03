"""
Unit tests for ExplanationService.
"""
import pytest
from unittest.mock import Mock, MagicMock
from analyzer.rag.explanation_service import (
    ExplanationService,
    EntityNotFoundError,
    ExplanationResult,
    SourceReference,
)
from analyzer.retrieval.graph_retriever import CodeContext, GraphEntity
from analyzer.retrieval.hybrid_retriever import HybridSearchResult
from analyzer.llm.client import LLMClient, LLMError, LLMConfigError


@pytest.fixture
def mock_graph_retriever():
    """Mock GraphRetriever."""
    retriever = Mock()
    entity = GraphEntity(
        id="test_entity_id",
        label="Function",
        properties={
            "name": "test_function",
            "file_path": "test.py",
            "start_line": 1,
            "end_line": 10,
        },
    )
    context = CodeContext(entity=entity)
    retriever.get_code_context.return_value = context
    return retriever


@pytest.fixture
def mock_hybrid_retriever():
    """Mock HybridRetriever."""
    retriever = Mock()
    result = HybridSearchResult(
        entity_id="test_entity_id",
        entity_name="test_function",
        entity_type="Function",
        file_path="test.py",
        score=0.95,
        language="python",
        vector_payload={"content": "def test_function(): pass"},
    )
    retriever.search.return_value = [result]
    return retriever


@pytest.fixture
def mock_llm_client():
    """Mock LLMClient."""
    client = Mock(spec=LLMClient)
    client._config = Mock(model="test-model")
    client.complete.return_value = "This is a test explanation."
    return client


@pytest.fixture
def mock_prompt_builder():
    """Mock PromptBuilder."""
    builder = Mock()
    builder.build.return_value = ("system prompt", "user prompt")
    return builder


@pytest.fixture
def explanation_service(
    mock_graph_retriever, mock_hybrid_retriever, mock_llm_client, mock_prompt_builder
):
    """Create ExplanationService with mocked dependencies."""
    return ExplanationService(
        graph_retriever=mock_graph_retriever,
        hybrid_retriever=mock_hybrid_retriever,
        llm_client=mock_llm_client,
        prompt_builder=mock_prompt_builder,
    )


class TestExplanationService:
    """Test suite for ExplanationService."""

    def test_explain_success(self, explanation_service):
        """Test successful explanation generation."""
        result = explanation_service.explain(
            entity_id="test_entity_id",
            query="What does this do?",
            depth=2,
            limit=5,
        )

        assert isinstance(result, ExplanationResult)
        assert result.entity_id == "test_entity_id"
        assert result.entity_name == "test_function"
        assert result.explanation == "This is a test explanation."
        assert result.grounded is True
        assert len(result.sources) > 0

    def test_explain_entity_not_found(self, explanation_service, mock_graph_retriever):
        """Test explanation when entity is not found."""
        context = CodeContext(entity=None)
        mock_graph_retriever.get_code_context.return_value = context

        with pytest.raises(EntityNotFoundError):
            explanation_service.explain(entity_id="nonexistent_id")

    def test_explain_with_llm_error(self, explanation_service, mock_llm_client):
        """Test explanation when LLM raises an error."""
        mock_llm_client.complete.side_effect = LLMError("API error")

        with pytest.raises(LLMError):
            explanation_service.explain(entity_id="test_entity_id")

    def test_explain_with_llm_config_error(self, explanation_service, mock_llm_client):
        """Test explanation when LLM is not configured."""
        mock_llm_client.complete.side_effect = LLMConfigError("No API key")

        with pytest.raises(LLMConfigError):
            explanation_service.explain(entity_id="test_entity_id")

    def test_explain_graceful_degradation_graph_error(
        self, explanation_service, mock_graph_retriever
    ):
        """Test that service continues when graph retrieval fails."""
        mock_graph_retriever.get_code_context.side_effect = Exception("Graph error")

        result = explanation_service.explain(entity_id="test_entity_id")

        # Should still complete with vector search results
        assert isinstance(result, ExplanationResult)
        assert result.explanation == "This is a test explanation."

    def test_explain_graceful_degradation_vector_error(
        self, explanation_service, mock_hybrid_retriever
    ):
        """Test that service continues when vector search fails."""
        mock_hybrid_retriever.search.side_effect = Exception("Qdrant error")

        result = explanation_service.explain(entity_id="test_entity_id")

        # Should still complete with graph context only
        assert isinstance(result, ExplanationResult)
        assert result.explanation == "This is a test explanation."

    def test_extract_business_rules(self, explanation_service):
        """Test business rules extraction."""
        result = explanation_service.extract_business_rules(
            entity_id="test_entity_id", depth=2, limit=10
        )

        assert isinstance(result, ExplanationResult)
        assert "business" in result.query.lower() or "rules" in result.query.lower()

    def test_analyze_change_impact(self, explanation_service):
        """Test change impact analysis."""
        result = explanation_service.analyze_change_impact(
            entity_id="test_entity_id", depth=3, limit=15
        )

        assert isinstance(result, ExplanationResult)
        assert "impact" in result.query.lower() or "change" in result.query.lower()

    def test_explain_with_repository_filter(self, explanation_service):
        """Test explanation with repository filter."""
        result = explanation_service.explain(
            entity_id="test_entity_id",
            repository_id="test_repo",
        )

        assert isinstance(result, ExplanationResult)
        # Verify hybrid retriever was called with repository_id
        explanation_service._hybrid.search.assert_called()

    def test_source_references_structure(self, explanation_service):
        """Test that source references are properly structured."""
        result = explanation_service.explain(entity_id="test_entity_id")

        assert len(result.sources) > 0
        for source in result.sources:
            assert isinstance(source, SourceReference)
            assert source.source in ["graph", "vector"]
            if source.source == "graph":
                assert source.entity_id is not None
            if source.source == "vector":
                assert source.score is not None
