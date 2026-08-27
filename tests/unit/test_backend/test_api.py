"""
Unit tests for the FastAPI backend.

No real Neo4j server is needed.  All GraphRetriever and Neo4jClient
dependencies are replaced by MagicMock via conftest.py fixtures.

Covered scenarios
-----------------
APP  Application creation and docs endpoints
H    Health endpoints
R    Repository endpoints
G    Graph / entity endpoints
S    Search / retrieval endpoints
V    Validation and error handling
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent.parent
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

from analyzer.retrieval.graph_retriever import CodeContext
from backend.main import app, create_app
from tests.unit.test_backend.conftest import (
    make_class_entity,
    make_code_context,
    make_entity,
    make_file_entity,
    make_method_entity,
    make_mock_retriever,
    make_repo_entity,
)


# ===========================================================================
# APP — application creation
# ===========================================================================


class TestAppCreation:
    def test_app_has_correct_title(self):
        assert app.title == "LegacyLens API"

    def test_app_has_version(self):
        assert app.version

    def test_docs_endpoint_accessible(self, client):
        r = client.get("/docs")
        assert r.status_code == 200

    def test_redoc_endpoint_accessible(self, client):
        r = client.get("/redoc")
        assert r.status_code == 200

    def test_openapi_json_accessible(self, client):
        r = client.get("/openapi.json")
        assert r.status_code == 200
        data = r.json()
        assert "paths" in data

    def test_create_app_returns_fastapi_instance(self):
        from fastapi import FastAPI
        instance = create_app()
        assert isinstance(instance, FastAPI)


# ===========================================================================
# H1 — GET /health
# ===========================================================================


class TestHealth:
    def test_health_returns_200(self, client):
        r = client.get("/health")
        assert r.status_code == 200

    def test_health_body_status_ok(self, client):
        data = r = client.get("/health").json()
        assert data["status"] == "ok"

    def test_health_body_has_service(self, client):
        data = client.get("/health").json()
        assert "service" in data
        assert data["service"] == "LegacyLens API"

    def test_health_body_has_version(self, client):
        data = client.get("/health").json()
        assert "version" in data
        assert data["version"]

    def test_health_schema_fields(self, client):
        data = client.get("/health").json()
        assert set(data.keys()) >= {"status", "service", "version"}


# ===========================================================================
# H2 — GET /health/neo4j
# ===========================================================================


class TestNeo4jHealth:
    def _make_settings(self, configured: bool) -> MagicMock:
        s = MagicMock()
        s.neo4j_configured = configured
        s.neo4j_uri = "bolt://localhost:7687"
        s.neo4j_username = "neo4j"
        s.neo4j_password = "secret"
        s.neo4j_database = "neo4j"
        s.app_name = "LegacyLens API"
        s.app_version = "0.7.0"
        return s

    def test_neo4j_health_ok_when_reachable(self):
        """When Neo4j is reachable the response should be 200 status:ok."""
        settings = self._make_settings(configured=True)

        with patch("backend.routers.health.Neo4jClient") as MockClient:
            instance = MockClient.return_value
            instance.connect.return_value = None
            instance.verify_connectivity.return_value = None
            instance.close.return_value = None

            from backend.config import get_settings
            from backend.dependencies import get_neo4j_client, get_graph_retriever
            app.dependency_overrides[get_settings] = lambda: settings
            app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
            app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()
            try:
                from fastapi.testclient import TestClient as TC
                c = TC(app)
                r = c.get("/health/neo4j")
            finally:
                app.dependency_overrides.clear()

        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_neo4j_health_unavailable_when_not_configured(self):
        settings = self._make_settings(configured=False)

        from backend.config import get_settings
        from backend.dependencies import get_neo4j_client, get_graph_retriever
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
        app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()
        try:
            from fastapi.testclient import TestClient as TC
            c = TC(app)
            r = c.get("/health/neo4j")
        finally:
            app.dependency_overrides.clear()

        assert r.status_code == 503
        assert r.json()["status"] == "unavailable"

    def test_neo4j_health_unavailable_on_connection_error(self):
        settings = self._make_settings(configured=True)

        with patch("backend.routers.health.Neo4jClient") as MockClient:
            instance = MockClient.return_value
            instance.connect.side_effect = Exception("connection refused")

            from backend.config import get_settings
            from backend.dependencies import get_neo4j_client, get_graph_retriever
            app.dependency_overrides[get_settings] = lambda: settings
            app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
            app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()
            try:
                from fastapi.testclient import TestClient as TC
                c = TC(app)
                r = c.get("/health/neo4j")
            finally:
                app.dependency_overrides.clear()

        assert r.status_code == 503
        assert r.json()["status"] == "unavailable"

    def test_neo4j_health_does_not_expose_credentials(self):
        settings = self._make_settings(configured=False)

        from backend.config import get_settings
        from backend.dependencies import get_neo4j_client, get_graph_retriever
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_neo4j_client] = lambda: MagicMock()
        app.dependency_overrides[get_graph_retriever] = lambda: MagicMock()
        try:
            from fastapi.testclient import TestClient as TC
            c = TC(app)
            r = c.get("/health/neo4j")
        finally:
            app.dependency_overrides.clear()

        body = r.text
        assert "secret" not in body
        assert "your_password_here" not in body


# ===========================================================================
# R — Repository endpoints
# ===========================================================================


class TestRepositories:
    def test_get_repository_found(self, client_factory):
        repo = make_repo_entity("repo1", "test_repo")
        r_mock = make_mock_retriever(get_repository=MagicMock(return_value=repo))
        c = client_factory(r_mock)

        r = c.get("/repositories/repo1")
        assert r.status_code == 200
        data = r.json()
        assert data["id"] == "repo1"
        assert data["name"] == "test_repo"

    def test_get_repository_not_found(self, client):
        r = client.get("/repositories/unknown_repo")
        assert r.status_code == 404
        assert "not found" in r.json()["detail"].lower()

    def test_get_repository_files_found(self, client_factory):
        repo = make_repo_entity("repo1")
        files = [make_file_entity("f1", "/a.py"), make_file_entity("f2", "/b.java", "java")]
        r_mock = make_mock_retriever(
            get_repository=MagicMock(return_value=repo),
            get_files_in_repository=MagicMock(return_value=files),
        )
        c = client_factory(r_mock)

        r = c.get("/repositories/repo1/files")
        assert r.status_code == 200
        data = r.json()
        assert data["count"] == 2
        fps = {item["file_path"] for item in data["items"]}
        assert "/a.py" in fps
        assert "/b.java" in fps

    def test_get_repository_files_repo_not_found(self, client):
        r = client.get("/repositories/no_such_repo/files")
        assert r.status_code == 404

    def test_get_repository_graph_found(self, client_factory):
        repo = make_repo_entity("repo1", "my_repo")
        files = [make_file_entity("f1")]
        r_mock = make_mock_retriever(
            get_repository=MagicMock(return_value=repo),
            get_files_in_repository=MagicMock(return_value=files),
        )
        c = client_factory(r_mock)

        r = c.get("/repositories/repo1/graph")
        assert r.status_code == 200
        data = r.json()
        assert data["repository_id"] == "repo1"
        assert data["repository_name"] == "my_repo"
        assert data["total_files"] == 1

    def test_get_repository_graph_not_found(self, client):
        r = client.get("/repositories/nope/graph")
        assert r.status_code == 404

    def test_get_repository_files_returns_language(self, client_factory):
        repo = make_repo_entity("r1")
        files = [make_file_entity("f1", "/a.java", "java")]
        r_mock = make_mock_retriever(
            get_repository=MagicMock(return_value=repo),
            get_files_in_repository=MagicMock(return_value=files),
        )
        c = client_factory(r_mock)
        r = c.get("/repositories/r1/files")
        assert r.json()["items"][0]["language"] == "java"


# ===========================================================================
# G — Graph / entity endpoints
# ===========================================================================


class TestGraphEntity:
    def test_get_entity_function_found(self, client_factory):
        fn = make_entity("fn1", "Function", "calculate")
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=fn),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1")
        assert r.status_code == 200
        data = r.json()
        assert data["id"] == "fn1"
        assert data["label"] == "Function"
        assert data["name"] == "calculate"

    def test_get_entity_method_found(self, client_factory):
        m = make_method_entity("m1", "bark", "Dog")
        r_mock = make_mock_retriever(
            get_method=MagicMock(return_value=m),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/m1")
        assert r.status_code == 200
        assert r.json()["label"] == "Method"
        assert r.json()["parent_class"] == "Dog"

    def test_get_entity_class_found(self, client_factory):
        cls = make_class_entity("c1", "Dog")
        r_mock = make_mock_retriever(
            get_class=MagicMock(return_value=cls),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/c1")
        assert r.status_code == 200
        assert r.json()["label"] == "Class"
        assert r.json()["name"] == "Dog"

    def test_get_entity_not_found(self, client):
        r = client.get("/graph/entity/nonexistent_id")
        assert r.status_code == 404
        assert "not found" in r.json()["detail"].lower()

    def test_get_entity_response_schema(self, client_factory):
        fn = make_entity("fn1", "Function", "calc", "/repo/utils.py", 0, 3, "int")
        r_mock = make_mock_retriever(get_function=MagicMock(return_value=fn))
        c = client_factory(r_mock)
        data = c.get("/graph/entity/fn1").json()
        assert "id" in data
        assert "label" in data
        assert "name" in data
        assert "file_path" in data
        assert "start_line" in data
        assert "end_line" in data


class TestGraphContext:
    def test_get_context_found(self, client_factory):
        entity = make_entity("fn1", "Function", "calculate")
        ctx = make_code_context(entity)
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_code_context=MagicMock(return_value=ctx),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/context")
        assert r.status_code == 200
        data = r.json()
        assert data["entity"]["id"] == "fn1"

    def test_get_context_default_depth(self, client_factory):
        entity = make_entity("fn1")
        ctx = make_code_context(entity)
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_code_context=MagicMock(return_value=ctx),
        )
        c = client_factory(r_mock)
        c.get("/graph/entity/fn1/context")
        # Default depth=2 is passed to get_code_context
        r_mock.get_code_context.assert_called_once_with("fn1", max_depth=2)

    def test_get_context_custom_depth(self, client_factory):
        entity = make_entity("fn1")
        ctx = make_code_context(entity)
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_code_context=MagicMock(return_value=ctx),
        )
        c = client_factory(r_mock)
        c.get("/graph/entity/fn1/context?depth=3")
        r_mock.get_code_context.assert_called_once_with("fn1", max_depth=3)

    def test_get_context_depth_too_large_rejected(self, client_factory):
        r_mock = make_mock_retriever()
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/context?depth=99")
        assert r.status_code == 422

    def test_get_context_depth_too_small_rejected(self, client_factory):
        r_mock = make_mock_retriever()
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/context?depth=0")
        assert r.status_code == 422

    def test_get_context_not_found(self, client):
        r = client.get("/graph/entity/no_such_id/context")
        assert r.status_code == 404

    def test_get_context_includes_callers_callees(self, client_factory):
        entity = make_entity("fn1")
        caller = make_method_entity("m1", "run")
        callee = make_entity("fn2", "Function", "helper")
        ctx = CodeContext(
            entity=entity,
            file=make_file_entity(),
            callers=[caller],
            callees=[callee],
        )
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_code_context=MagicMock(return_value=ctx),
        )
        c = client_factory(r_mock)
        data = c.get("/graph/entity/fn1/context").json()
        assert len(data["callers"]) == 1
        assert len(data["callees"]) == 1
        assert data["callers"][0]["name"] == "run"
        assert data["callees"][0]["name"] == "helper"

    def test_get_context_class_entity(self, client_factory):
        cls_entity = make_class_entity("c1", "Dog")
        method = make_method_entity("m1", "bark", "Dog")
        parent = make_class_entity("p1", "Animal")
        ctx = CodeContext(
            entity=cls_entity,
            file=make_file_entity(),
            methods=[method],
            parents=[parent],
        )
        r_mock = make_mock_retriever(
            get_class=MagicMock(return_value=cls_entity),
            get_code_context=MagicMock(return_value=ctx),
        )
        c = client_factory(r_mock)
        data = c.get("/graph/entity/c1/context").json()
        assert data["entity"]["label"] == "Class"
        assert len(data["methods"]) == 1
        assert len(data["parents"]) == 1


class TestGraphCallGraph:
    def test_get_callers(self, client_factory):
        entity = make_entity("fn1")
        caller = make_method_entity("m1", "run")
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_callers=MagicMock(return_value=[caller]),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/callers")
        assert r.status_code == 200
        data = r.json()
        assert data["count"] == 1
        assert data["items"][0]["name"] == "run"

    def test_get_callers_entity_not_found(self, client):
        r = client.get("/graph/entity/ghost_id/callers")
        assert r.status_code == 404

    def test_get_callees(self, client_factory):
        entity = make_entity("fn1")
        callee = make_entity("fn2", "Function", "helper")
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_callees=MagicMock(return_value=[callee]),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/callees")
        assert r.status_code == 200
        assert r.json()["count"] == 1

    def test_get_callees_entity_not_found(self, client):
        r = client.get("/graph/entity/ghost_id/callees")
        assert r.status_code == 404

    def test_get_dependencies(self, client_factory):
        entity = make_entity("fn1")
        dep1 = make_entity("fn2", "Function", "alpha")
        dep2 = make_entity("fn3", "Function", "beta")
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_dependencies=MagicMock(return_value=[dep1, dep2]),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/dependencies")
        assert r.status_code == 200
        assert r.json()["count"] == 2

    def test_get_dependencies_entity_not_found(self, client):
        r = client.get("/graph/entity/ghost/dependencies")
        assert r.status_code == 404

    def test_get_dependents(self, client_factory):
        entity = make_entity("fn1")
        dep = make_method_entity("m1", "caller_method")
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_dependents=MagicMock(return_value=[dep]),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/dependents")
        assert r.status_code == 200
        assert r.json()["count"] == 1

    def test_get_dependents_entity_not_found(self, client):
        r = client.get("/graph/entity/ghost/dependents")
        assert r.status_code == 404

    def test_get_related_default_depth(self, client_factory):
        entity = make_entity("fn1")
        related = [make_entity("fn2", "Function", "neighbour")]
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_related_code=MagicMock(return_value=related),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/related")
        assert r.status_code == 200
        # Default depth=1
        r_mock.get_related_code.assert_called_once_with("fn1", depth=1)

    def test_get_related_custom_depth(self, client_factory):
        entity = make_entity("fn1")
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_related_code=MagicMock(return_value=[]),
        )
        c = client_factory(r_mock)
        c.get("/graph/entity/fn1/related?depth=4")
        r_mock.get_related_code.assert_called_once_with("fn1", depth=4)

    def test_get_related_depth_too_large(self, client_factory):
        r_mock = make_mock_retriever()
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/related?depth=10")
        assert r.status_code == 422

    def test_get_related_entity_not_found(self, client):
        r = client.get("/graph/entity/ghost/related")
        assert r.status_code == 404

    def test_get_related_empty(self, client_factory):
        entity = make_entity("fn1")
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_related_code=MagicMock(return_value=[]),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/related")
        assert r.status_code == 200
        assert r.json()["count"] == 0
        assert r.json()["items"] == []


# ===========================================================================
# S — Search / retrieval endpoints
# ===========================================================================


class TestSearch:
    def test_search_entities_returns_results(self, client_factory):
        results = [
            make_entity("fn1", "Function", "calculate"),
            make_entity("fn2", "Function", "calculateTax"),
        ]
        r_mock = make_mock_retriever(
            search_code_entities=MagicMock(return_value=results)
        )
        c = client_factory(r_mock)
        r = c.get("/search/entities?q=calc")
        assert r.status_code == 200
        data = r.json()
        assert data["query"] == "calc"
        assert data["count"] == 2

    def test_search_entities_calls_retriever(self, client_factory):
        r_mock = make_mock_retriever(
            search_code_entities=MagicMock(return_value=[])
        )
        c = client_factory(r_mock)
        c.get("/search/entities?q=bark")
        r_mock.search_code_entities.assert_called_once_with("bark")

    def test_search_entities_empty_query_rejected(self, client_factory):
        r_mock = make_mock_retriever()
        c = client_factory(r_mock)
        r = c.get("/search/entities?q=")
        assert r.status_code == 422

    def test_search_entities_missing_q_rejected(self, client_factory):
        r_mock = make_mock_retriever()
        c = client_factory(r_mock)
        r = c.get("/search/entities")
        assert r.status_code == 422

    def test_search_entities_no_results(self, client_factory):
        r_mock = make_mock_retriever(
            search_code_entities=MagicMock(return_value=[])
        )
        c = client_factory(r_mock)
        r = c.get("/search/entities?q=zzz_not_found")
        assert r.status_code == 200
        assert r.json()["count"] == 0

    def test_search_entities_result_schema(self, client_factory):
        entity = make_entity("fn1", "Function", "calc", "/repo/utils.py", 0, 5)
        r_mock = make_mock_retriever(
            search_code_entities=MagicMock(return_value=[entity])
        )
        c = client_factory(r_mock)
        item = c.get("/search/entities?q=calc").json()["items"][0]
        assert "id" in item
        assert "label" in item
        assert "name" in item
        assert "file_path" in item

    def test_find_by_name_found(self, client_factory):
        results = [make_entity("fn1", "Function", "bark")]
        r_mock = make_mock_retriever(
            find_entities_by_name=MagicMock(return_value=results)
        )
        c = client_factory(r_mock)
        r = c.get("/search/name/bark")
        assert r.status_code == 200
        data = r.json()
        assert data["count"] == 1
        assert data["items"][0]["name"] == "bark"

    def test_find_by_name_calls_retriever(self, client_factory):
        r_mock = make_mock_retriever(
            find_entities_by_name=MagicMock(return_value=[])
        )
        c = client_factory(r_mock)
        c.get("/search/name/myFunction")
        r_mock.find_entities_by_name.assert_called_once_with("myFunction")

    def test_find_by_name_not_found_returns_empty(self, client_factory):
        r_mock = make_mock_retriever(
            find_entities_by_name=MagicMock(return_value=[])
        )
        c = client_factory(r_mock)
        r = c.get("/search/name/ghostFunction")
        assert r.status_code == 200
        assert r.json()["count"] == 0

    def test_find_by_name_multiple_results(self, client_factory):
        results = [
            make_entity("fn1", "Function", "bark", "/repo/a.py"),
            make_method_entity("m1", "bark", "Dog"),
        ]
        r_mock = make_mock_retriever(
            find_entities_by_name=MagicMock(return_value=results)
        )
        c = client_factory(r_mock)
        data = c.get("/search/name/bark").json()
        assert data["count"] == 2


# ===========================================================================
# V — Validation and error handling
# ===========================================================================


class TestValidation:
    def test_404_for_unknown_route(self, client):
        r = client.get("/nonexistent_endpoint")
        assert r.status_code == 404

    def test_depth_1_is_valid(self, client_factory):
        entity = make_entity("fn1")
        ctx = make_code_context(entity)
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_code_context=MagicMock(return_value=ctx),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/context?depth=1")
        assert r.status_code == 200

    def test_depth_5_is_valid(self, client_factory):
        entity = make_entity("fn1")
        ctx = make_code_context(entity)
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_code_context=MagicMock(return_value=ctx),
        )
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/context?depth=5")
        assert r.status_code == 200

    def test_depth_6_rejected(self, client_factory):
        r_mock = make_mock_retriever()
        c = client_factory(r_mock)
        r = c.get("/graph/entity/fn1/context?depth=6")
        assert r.status_code == 422

    def test_entity_id_not_leaked_in_404_detail(self, client):
        """404 detail should mention the id but not expose internals."""
        r = client.get("/graph/entity/my_secret_id/context")
        detail = r.json()["detail"]
        assert "my_secret_id" in detail  # ID is mentioned
        # No stack trace keywords
        assert "Traceback" not in detail
        assert "Exception" not in detail

    def test_neo4j_503_when_not_configured(self, client):
        """When Neo4j credentials missing, dependency raises 503."""
        from backend.dependencies import get_graph_retriever as real_dep
        from backend.main import app as the_app

        # Remove override so the real dependency runs
        original = the_app.dependency_overrides.copy()
        the_app.dependency_overrides.clear()

        with patch("backend.dependencies.get_settings") as mock_s:
            s = MagicMock()
            s.neo4j_configured = False
            mock_s.return_value = s
            from fastapi.testclient import TestClient
            tc = TestClient(the_app, raise_server_exceptions=False)
            r = tc.get("/graph/entity/some_id")

        the_app.dependency_overrides.update(original)
        assert r.status_code == 503


# ===========================================================================
# Additional schema / response structure tests
# ===========================================================================


class TestResponseSchemas:
    def test_entity_list_response_has_count(self, client_factory):
        entities = [make_entity("fn1"), make_entity("fn2")]
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entities[0]),
            get_callers=MagicMock(return_value=entities),
        )
        c = client_factory(r_mock)
        data = c.get("/graph/entity/fn1/callers").json()
        assert "count" in data
        assert "items" in data
        assert data["count"] == len(data["items"])

    def test_repository_response_schema(self, client_factory):
        repo = make_repo_entity("r1", "repo_name")
        r_mock = make_mock_retriever(get_repository=MagicMock(return_value=repo))
        c = client_factory(r_mock)
        data = c.get("/repositories/r1").json()
        assert "id" in data
        assert "name" in data

    def test_file_list_response_schema(self, client_factory):
        repo = make_repo_entity("r1")
        files = [make_file_entity("f1", "/a.py"), make_file_entity("f2", "/b.py")]
        r_mock = make_mock_retriever(
            get_repository=MagicMock(return_value=repo),
            get_files_in_repository=MagicMock(return_value=files),
        )
        c = client_factory(r_mock)
        data = c.get("/repositories/r1/files").json()
        assert "items" in data
        assert "count" in data
        for item in data["items"]:
            assert "id" in item
            assert "file_path" in item

    def test_search_result_includes_query(self, client_factory):
        r_mock = make_mock_retriever(search_code_entities=MagicMock(return_value=[]))
        c = client_factory(r_mock)
        data = c.get("/search/entities?q=myquery").json()
        assert data["query"] == "myquery"

    def test_context_response_has_all_fields(self, client_factory):
        entity = make_entity("fn1")
        ctx = make_code_context(entity)
        r_mock = make_mock_retriever(
            get_function=MagicMock(return_value=entity),
            get_code_context=MagicMock(return_value=ctx),
        )
        c = client_factory(r_mock)
        data = c.get("/graph/entity/fn1/context").json()
        for field in ("entity", "file", "methods", "parents", "children",
                      "callers", "callees", "related_entities"):
            assert field in data
