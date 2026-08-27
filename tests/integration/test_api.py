"""
Integration tests for the FastAPI backend against a live Neo4j instance.

Automatically skipped when Neo4j is not reachable so the CI suite stays
green without a database.

Setup::

    docker compose up -d neo4j

    export NEO4J_URI=bolt://localhost:7687
    export NEO4J_USERNAME=neo4j
    export NEO4J_PASSWORD=your_password

    python -m pytest tests/integration/test_api.py -v
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

from analyzer.graph.builder import GraphBuilder
from analyzer.graph.neo4j_client import Neo4jClient
from analyzer.graph.schema import GraphSchema
from analyzer.models.code_intelligence import (
    Call,
    CodeClass,
    CodeFunction,
    EntityType,
    RepositoryFile,
    ResolutionStatus,
    SourceLocation,
)


# ---------------------------------------------------------------------------
# Skip marker
# ---------------------------------------------------------------------------


def _neo4j_available() -> bool:
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    username = os.environ.get("NEO4J_USERNAME", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD", "neo4j")
    try:
        c = Neo4jClient(uri=uri, username=username, password=password)
        c.connect()
        c.verify_connectivity()
        c.close()
        return True
    except Exception:
        return False


neo4j_available = pytest.mark.skipif(
    not _neo4j_available(),
    reason="Neo4j not reachable — set NEO4J_URI/NEO4J_USERNAME/NEO4J_PASSWORD",
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def neo4j_client():
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    username = os.environ.get("NEO4J_USERNAME", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD", "neo4j")
    database = os.environ.get("NEO4J_DATABASE", "neo4j")
    c = Neo4jClient(uri=uri, username=username, password=password, database=database)
    c.connect()
    yield c
    c.close()


@pytest.fixture(autouse=True)
def _clean(neo4j_client):
    neo4j_client.execute_query("MATCH (n) DETACH DELETE n")
    yield
    neo4j_client.execute_query("MATCH (n) DETACH DELETE n")


@pytest.fixture(scope="module")
def api_client():
    """TestClient that uses the real Neo4j dependency chain."""
    # Set env vars before importing the app so Settings picks them up
    os.environ.setdefault("NEO4J_URI", "bolt://localhost:7687")
    os.environ.setdefault("NEO4J_USERNAME", "neo4j")
    os.environ.setdefault("NEO4J_PASSWORD", "neo4j")

    from backend.config import get_settings
    get_settings.cache_clear()

    from backend.main import app
    return TestClient(app)


# ---------------------------------------------------------------------------
# CIM helpers
# ---------------------------------------------------------------------------


def _loc(s=0, e=1):
    return SourceLocation(start_line=s, end_line=e)


def _make_id(fp, q):
    return hashlib.sha256(f"{fp}::{q}".encode()).hexdigest()[:16]


def _fn(fp, name, parent=None, calls=None):
    fid = _make_id(fp, f"{parent}.{name}" if parent else name)
    etype = EntityType.METHOD if parent else EntityType.FUNCTION
    return CodeFunction(
        id=fid, entity_type=etype, name=name, file_path=fp,
        location=_loc(), parent_class=parent, calls=calls or [],
    )


def _cls(fp, name, parents=None, methods=None):
    return CodeClass(
        id=_make_id(fp, name), name=name, file_path=fp,
        location=_loc(), parent_classes=parents or [], methods=methods or [],
    )


def _rf(fp, language="python", classes=None, functions=None):
    return RepositoryFile(
        id=hashlib.md5(fp.encode()).hexdigest(),
        file_path=fp, language=language,
        classes=classes or [], functions=functions or [],
    )


def _resolved_call(callee_name, target_id):
    return Call(
        callee_name=callee_name, target_id=target_id,
        target_name=callee_name, resolution_status=ResolutionStatus.RESOLVED,
        location=_loc(),
    )


def _populate(neo4j_client, repo_id="integration_repo"):
    """Build a small but representative graph."""
    calc = _fn("/repo/utils.py", "calculate")
    rf_utils = _rf("/repo/utils.py", functions=[calc])

    speak = _fn("/repo/animals.py", "speak", parent="Animal")
    bark = _fn("/repo/animals.py", "bark", parent="Dog",
               calls=[_resolved_call("speak", speak.id)])
    animal_cls = _cls("/repo/animals.py", "Animal", methods=[speak])
    dog_cls = _cls("/repo/animals.py", "Dog", parents=["Animal"], methods=[bark])
    rf_animals = _rf("/repo/animals.py", classes=[animal_cls, dog_cls])

    process = _fn("/repo/main.py", "process",
                  calls=[_resolved_call("calculate", calc.id)])
    rf_main = _rf("/repo/main.py", functions=[process])

    GraphSchema(neo4j_client).apply()
    GraphBuilder(neo4j_client).build(
        repo_id, "integration_repo", [rf_utils, rf_animals, rf_main]
    )

    return {
        "repo_id": repo_id,
        "calc": calc, "speak": speak, "bark": bark,
        "animal_cls": animal_cls, "dog_cls": dog_cls,
        "process": process,
        "rf_utils": rf_utils, "rf_animals": rf_animals, "rf_main": rf_main,
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@neo4j_available
def test_health_ok(api_client):
    r = api_client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


@neo4j_available
def test_health_neo4j_reachable(api_client):
    r = api_client.get("/health/neo4j")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


@neo4j_available
def test_get_repository(api_client, neo4j_client):
    data = _populate(neo4j_client)
    r = api_client.get(f"/repositories/{data['repo_id']}")
    assert r.status_code == 200
    assert r.json()["id"] == data["repo_id"]


@neo4j_available
def test_get_repository_not_found(api_client):
    r = api_client.get("/repositories/no_such_repo")
    assert r.status_code == 404


@neo4j_available
def test_get_repository_files(api_client, neo4j_client):
    data = _populate(neo4j_client)
    r = api_client.get(f"/repositories/{data['repo_id']}/files")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 3
    fps = {item["file_path"] for item in body["items"]}
    assert "/repo/utils.py" in fps
    assert "/repo/animals.py" in fps
    assert "/repo/main.py" in fps


@neo4j_available
def test_get_repository_graph(api_client, neo4j_client):
    data = _populate(neo4j_client)
    r = api_client.get(f"/repositories/{data['repo_id']}/graph")
    assert r.status_code == 200
    body = r.json()
    assert body["total_files"] == 3
    assert body["repository_name"] == "integration_repo"


@neo4j_available
def test_get_function_entity(api_client, neo4j_client):
    data = _populate(neo4j_client)
    calc_id = data["calc"].id
    r = api_client.get(f"/graph/entity/{calc_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == calc_id
    assert body["label"] == "Function"
    assert body["name"] == "calculate"


@neo4j_available
def test_get_method_entity(api_client, neo4j_client):
    data = _populate(neo4j_client)
    bark_id = data["bark"].id
    r = api_client.get(f"/graph/entity/{bark_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["label"] == "Method"
    assert body["name"] == "bark"
    assert body["parent_class"] == "Dog"


@neo4j_available
def test_get_entity_not_found(api_client):
    r = api_client.get("/graph/entity/nonexistent_entity_id")
    assert r.status_code == 404


@neo4j_available
def test_get_entity_context(api_client, neo4j_client):
    data = _populate(neo4j_client)
    bark_id = data["bark"].id
    r = api_client.get(f"/graph/entity/{bark_id}/context")
    assert r.status_code == 200
    body = r.json()
    assert body["entity"]["name"] == "bark"
    assert body["file"] is not None


@neo4j_available
def test_get_callers(api_client, neo4j_client):
    data = _populate(neo4j_client)
    calc_id = data["calc"].id
    r = api_client.get(f"/graph/entity/{calc_id}/callers")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] >= 1
    names = {item["name"] for item in body["items"]}
    assert "process" in names


@neo4j_available
def test_get_callees(api_client, neo4j_client):
    data = _populate(neo4j_client)
    process_id = data["process"].id
    r = api_client.get(f"/graph/entity/{process_id}/callees")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] >= 1
    names = {item["name"] for item in body["items"]}
    assert "calculate" in names


@neo4j_available
def test_get_dependencies(api_client, neo4j_client):
    data = _populate(neo4j_client)
    process_id = data["process"].id
    r = api_client.get(f"/graph/entity/{process_id}/dependencies")
    assert r.status_code == 200
    assert r.json()["count"] >= 1


@neo4j_available
def test_get_dependents(api_client, neo4j_client):
    data = _populate(neo4j_client)
    calc_id = data["calc"].id
    r = api_client.get(f"/graph/entity/{calc_id}/dependents")
    assert r.status_code == 200
    assert r.json()["count"] >= 1


@neo4j_available
def test_get_related(api_client, neo4j_client):
    data = _populate(neo4j_client)
    bark_id = data["bark"].id
    r = api_client.get(f"/graph/entity/{bark_id}/related?depth=2")
    assert r.status_code == 200


@neo4j_available
def test_search_entities(api_client, neo4j_client):
    _populate(neo4j_client)
    r = api_client.get("/search/entities?q=calc")
    assert r.status_code == 200
    body = r.json()
    assert body["query"] == "calc"
    assert body["count"] >= 1
    names = {item["name"] for item in body["items"]}
    assert "calculate" in names


@neo4j_available
def test_search_entities_no_results(api_client, neo4j_client):
    _populate(neo4j_client)
    r = api_client.get("/search/entities?q=zzz_not_a_real_name")
    assert r.status_code == 200
    assert r.json()["count"] == 0


@neo4j_available
def test_find_by_name(api_client, neo4j_client):
    _populate(neo4j_client)
    r = api_client.get("/search/name/bark")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1
    assert body["items"][0]["name"] == "bark"


@neo4j_available
def test_context_depth_validation_rejected(api_client, neo4j_client):
    data = _populate(neo4j_client)
    bark_id = data["bark"].id
    r = api_client.get(f"/graph/entity/{bark_id}/context?depth=99")
    assert r.status_code == 422


@neo4j_available
def test_docs_available(api_client):
    r = api_client.get("/docs")
    assert r.status_code == 200
