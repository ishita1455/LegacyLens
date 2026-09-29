"""
Unit tests for explanation endpoints.
"""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import Mock, patch
from backend.main import app
from analyzer.rag.explanation_service import (
    ExplanationResult,
    SourceReference,
    EntityNotFoundError,
)
from analyzer.llm.client import LLMError, LLMConfigError

client = TestClient(app)


@pytest.fixture
def mock_explanation_service():
    """Create mock explanation service."""
    with patch("backend.routers.explain.get_explanation_service") as mock:
        service = Mock()
        result = ExplanationResult(
            entity_id="test_id",
            entity_name="test_function",
            entity_type="Function",
            explanation="Test explanation",
            query="Test query",
            sources=[
                SourceReference(
                    source="graph",
                    entity_id="test_id",
                    entity_name="test_function",
                    entity_type="Function",
                    file_path="test.py",
                )
            ],
            model="test-model",
            grounded=True,
        )
        service.explain.return_value = result
        service.extract_business_rules.return_value = result
        service.analyze_change_impact.return_value = result
        mock.return_value = service
        yield service


class TestExplainEndpoints:
    """Test suite for /explain endpoints."""

    def test_explain_entity_success(self, mock_explanation_service):
        """Test successful entity explanation."""
        response = client.post(
            "/explain/test_id",
            json={"query": "What does this do?", "depth": 2, "limit": 5},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["entity_id"] == "test_id"
        assert data["entity_name"] == "test_function"
        assert data["explanation"] == "Test explanation"
        assert data["grounded"] is True
        assert len(data["sources"]) > 0

    def test_explain_entity_not_found(self, mock_explanation_service):
        """Test explanation when entity doesn't exist."""
        mock_explanation_service.explain.side_effect = EntityNotFoundError(
            "Entity not found"
        )

        response = client.post("/explain/nonexistent_id", json={})

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_explain_llm_config_error(self, mock_explanation_service):
        """Test explanation when LLM is not configured."""
        mock_explanation_service.explain.side_effect = LLMConfigError("No API key")

        response = client.post("/explain/test_id", json={})

        assert response.status_code == 503
        assert "not configured" in response.json()["detail"].lower()

    def test_explain_llm_error(self, mock_explanation_service):
        """Test explanation when LLM API fails."""
        mock_explanation_service.explain.side_effect = LLMError("API error")

        response = client.post("/explain/test_id", json={})

        assert response.status_code == 503

    def test_explain_validation_error(self):
        """Test explanation with invalid parameters."""
        response = client.post(
            "/explain/test_id",
            json={"depth": 10, "limit": 100},  # Out of range
        )

        assert response.status_code == 422

    def test_business_rules_endpoint(self, mock_explanation_service):
        """Test business rules extraction endpoint."""
        response = client.post(
            "/explain/test_id/business-rules",
            json={"depth": 2, "limit": 10},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["entity_id"] == "test_id"
        mock_explanation_service.extract_business_rules.assert_called_once()

    def test_change_impact_endpoint(self, mock_explanation_service):
        """Test change impact analysis endpoint."""
        response = client.post(
            "/explain/test_id/change-impact",
            json={"depth": 3, "limit": 15},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["entity_id"] == "test_id"
        mock_explanation_service.analyze_change_impact.assert_called_once()

    def test_explain_with_repository_filter(self, mock_explanation_service):
        """Test explanation with repository filter."""
        response = client.post(
            "/explain/test_id",
            json={"repository_id": "test_repo"},
        )

        assert response.status_code == 200
        mock_explanation_service.explain.assert_called_once()
        call_kwargs = mock_explanation_service.explain.call_args[1]
        assert call_kwargs["repository_id"] == "test_repo"

    def test_explain_default_parameters(self, mock_explanation_service):
        """Test that default parameters are applied correctly."""
        response = client.post("/explain/test_id", json={})

        assert response.status_code == 200
        mock_explanation_service.explain.assert_called_once()
        call_kwargs = mock_explanation_service.explain.call_args[1]
        assert call_kwargs["depth"] == 2  # Default
        assert call_kwargs["limit"] == 5  # Default
