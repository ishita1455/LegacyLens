"""
Unit test for ExplanationResponse context mapping.
Tests task 1.3: Map CodeContext to response in from_explanation_result
"""
import sys
import pytest
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(project_root))

from backend.schemas.explanation import ExplanationResponse
from analyzer.rag.explanation_service import ExplanationResult, SourceReference
from analyzer.retrieval.graph_retriever import CodeContext, GraphEntity


def test_explanation_response_without_context():
    """Test that ExplanationResponse handles None context correctly."""
    result = ExplanationResult(
        entity_id="test_id",
        entity_name="test_function",
        entity_type="Function",
        explanation="Test explanation",
        query="What does this do?",
        sources=[],
        model="test-model",
        grounded=True,
        context=None,  # No context
    )
    
    response = ExplanationResponse.from_explanation_result(result)
    
    assert response.entity_id == "test_id"
    assert response.entity_name == "test_function"
    assert response.context is None


def test_explanation_response_with_empty_context():
    """Test that ExplanationResponse handles empty context correctly."""
    context = CodeContext(
        callers=[],
        callees=[],
        related_entities=[],
    )
    
    result = ExplanationResult(
        entity_id="test_id",
        entity_name="test_function",
        entity_type="Function",
        explanation="Test explanation",
        query="What does this do?",
        sources=[],
        model="test-model",
        grounded=True,
        context=context,
    )
    
    response = ExplanationResponse.from_explanation_result(result)
    
    assert response.context is not None
    assert response.context.callers == []
    assert response.context.callees == []
    assert response.context.related == []


def test_explanation_response_with_context():
    """Test that ExplanationResponse correctly maps CodeContext to CodeContextPayload."""
    # Create mock GraphEntity objects
    caller_entity = GraphEntity(
        id="caller_id",
        label="Function",
        properties={
            "name": "caller_function",
            "file_path": "/path/to/caller.py",
        }
    )
    
    callee_entity = GraphEntity(
        id="callee_id",
        label="Method",
        properties={
            "name": "callee_method",
            "file_path": "/path/to/callee.py",
        }
    )
    
    related_entity = GraphEntity(
        id="related_id",
        label="Class",
        properties={
            "name": "RelatedClass",
            "file_path": "/path/to/related.py",
        }
    )
    
    context = CodeContext(
        callers=[caller_entity],
        callees=[callee_entity],
        related_entities=[related_entity],
    )
    
    result = ExplanationResult(
        entity_id="test_id",
        entity_name="test_function",
        entity_type="Function",
        explanation="Test explanation",
        query="What does this do?",
        sources=[],
        model="test-model",
        grounded=True,
        context=context,
    )
    
    response = ExplanationResponse.from_explanation_result(result)
    
    # Verify context is mapped correctly
    assert response.context is not None
    
    # Check callers
    assert len(response.context.callers) == 1
    assert response.context.callers[0].id == "caller_id"
    assert response.context.callers[0].name == "caller_function"
    assert response.context.callers[0].label == "Function"
    assert response.context.callers[0].file_path == "/path/to/caller.py"
    
    # Check callees
    assert len(response.context.callees) == 1
    assert response.context.callees[0].id == "callee_id"
    assert response.context.callees[0].name == "callee_method"
    assert response.context.callees[0].label == "Method"
    assert response.context.callees[0].file_path == "/path/to/callee.py"
    
    # Check related
    assert len(response.context.related) == 1
    assert response.context.related[0].id == "related_id"
    assert response.context.related[0].name == "RelatedClass"
    assert response.context.related[0].label == "Class"
    assert response.context.related[0].file_path == "/path/to/related.py"


def test_explanation_response_with_missing_properties():
    """Test that ExplanationResponse handles entities with missing properties."""
    entity = GraphEntity(
        id="test_id",
        label="Function",
        properties={}  # No name or file_path
    )
    
    context = CodeContext(
        callers=[entity],
        callees=[],
        related_entities=[],
    )
    
    result = ExplanationResult(
        entity_id="test_id",
        entity_name="test_function",
        entity_type="Function",
        explanation="Test explanation",
        query="What does this do?",
        sources=[],
        model="test-model",
        grounded=True,
        context=context,
    )
    
    response = ExplanationResponse.from_explanation_result(result)
    
    # Should handle missing properties gracefully
    assert response.context is not None
    assert len(response.context.callers) == 1
    assert response.context.callers[0].id == "test_id"
    assert response.context.callers[0].name == ""  # Default to empty string
    assert response.context.callers[0].label == "Function"
    assert response.context.callers[0].file_path is None  # Default to None


def test_explanation_response_json_serialization():
    """Test that ExplanationResponse with context can be serialized to JSON."""
    entity = GraphEntity(
        id="test_id",
        label="Function",
        properties={
            "name": "test_function",
            "file_path": "/path/to/test.py",
        }
    )
    
    context = CodeContext(
        callers=[entity],
        callees=[],
        related_entities=[],
    )
    
    result = ExplanationResult(
        entity_id="test_id",
        entity_name="test_function",
        entity_type="Function",
        explanation="Test explanation",
        query="What does this do?",
        sources=[],
        model="test-model",
        grounded=True,
        context=context,
    )
    
    response = ExplanationResponse.from_explanation_result(result)
    
    # Should be able to serialize to JSON
    json_dict = response.model_dump()
    
    assert json_dict["context"] is not None
    assert "callers" in json_dict["context"]
    assert "callees" in json_dict["context"]
    assert "related" in json_dict["context"]
    assert len(json_dict["context"]["callers"]) == 1
    assert json_dict["context"]["callers"][0]["id"] == "test_id"
