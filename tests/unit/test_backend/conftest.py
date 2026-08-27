"""
Shared fixtures for backend unit tests.

The entire Neo4j / GraphRetriever dependency chain is overridden with
lightweight MagicMock objects so no real database is needed.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent.parent
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

from analyzer.retrieval.graph_retriever import CodeContext, GraphEntity, GraphRetriever
from backend.dependencies import get_graph_retriever, get_neo4j_client
from backend.main import app


# ---------------------------------------------------------------------------
# Helpers — build realistic-looking GraphEntity stubs
# ---------------------------------------------------------------------------


def make_entity(
    entity_id: str = "abc123",
    label: str = "Function",
    name: str = "calculate",
    file_path: str = "/repo/utils.py",
    start_line: int = 0,
    end_line: int = 5,
    return_type: Optional[str] = "int",
    parent_class: Optional[str] = None,
    language: Optional[str] = None,
) -> GraphEntity:
    props: dict[str, Any] = {
        "name": name,
        "file_path": file_path,
        "start_line": start_line,
        "end_line": end_line,
    }
    if return_type is not None:
        props["return_type"] = return_type
    if parent_class is not None:
        props["parent_class"] = parent_class
    if language is not None:
        props["language"] = language
    return GraphEntity(id=entity_id, label=label, properties=props)


def make_method_entity(
    entity_id: str = "method1",
    name: str = "bark",
    parent_class: str = "Dog",
) -> GraphEntity:
    return make_entity(
        entity_id=entity_id,
        label="Method",
        name=name,
        parent_class=parent_class,
        return_type="str",
    )


def make_class_entity(
    entity_id: str = "cls1",
    name: str = "Dog",
) -> GraphEntity:
    return make_entity(entity_id=entity_id, label="Class", name=name, return_type=None)


def make_file_entity(
    entity_id: str = "file1",
    file_path: str = "/repo/dog.py",
    language: str = "python",
) -> GraphEntity:
    return GraphEntity(
        id=entity_id,
        label="File",
        properties={"file_path": file_path, "language": language},
    )


def make_repo_entity(
    entity_id: str = "repo1",
    name: str = "my_repo",
) -> GraphEntity:
    return GraphEntity(id=entity_id, label="Repository", properties={"name": name})


def make_code_context(entity: Optional[GraphEntity] = None) -> CodeContext:
    if entity is None:
        entity = make_entity()
    return CodeContext(
        entity=entity,
        file=make_file_entity(),
        parent_class=None,
        methods=[],
        parents=[],
        children=[],
        callers=[],
        callees=[],
        related_entities=[],
    )


# ---------------------------------------------------------------------------
# Mock retriever factory
# ---------------------------------------------------------------------------


def make_mock_retriever(**overrides) -> MagicMock:
    """Return a MagicMock with sensible defaults for all retriever methods."""
    m = MagicMock(spec=GraphRetriever)

    # By default, every "get_*" that can return None returns None
    # (tests override individual methods as needed).
    m.get_repository.return_value = None
    m.get_file.return_value = None
    m.get_class.return_value = None
    m.get_function.return_value = None
    m.get_method.return_value = None
    m.get_files_in_repository.return_value = []
    m.get_file_definitions.return_value = []
    m.get_class_methods.return_value = []
    m.get_class_parents.return_value = []
    m.get_class_children.return_value = []
    m.get_callers.return_value = []
    m.get_callees.return_value = []
    m.get_dependencies.return_value = []
    m.get_dependents.return_value = []
    m.get_related_code.return_value = []
    m.get_code_context.return_value = CodeContext()
    m.find_entity_by_name.return_value = None
    m.find_entities_by_name.return_value = []
    m.search_code_entities.return_value = []

    for attr, val in overrides.items():
        setattr(m, attr, val)

    return m


# ---------------------------------------------------------------------------
# Pytest fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def mock_retriever() -> MagicMock:
    """A fresh mock retriever with all methods returning empty defaults."""
    return make_mock_retriever()


@pytest.fixture()
def client(mock_retriever) -> TestClient:
    """TestClient with the GraphRetriever dependency overridden."""
    app.dependency_overrides[get_graph_retriever] = lambda: mock_retriever
    app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def client_factory():
    """
    Factory fixture — call with a pre-configured mock_retriever.

    Usage::

        def test_something(client_factory):
            r = make_mock_retriever(get_function=MagicMock(return_value=entity))
            c = client_factory(r)
            resp = c.get("/graph/entity/abc123")
    """
    created: list = []

    def _make(retriever: MagicMock) -> TestClient:
        app.dependency_overrides[get_graph_retriever] = lambda: retriever
        app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
        tc = TestClient(app)
        created.append(tc)
        return tc

    yield _make

    app.dependency_overrides.clear()
