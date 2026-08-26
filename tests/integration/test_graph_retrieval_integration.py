"""
Integration tests for GraphRetriever against a live Neo4j instance.

These tests are automatically skipped when Neo4j is not reachable so the
CI suite stays green without a database.

Setup::

    docker compose up -d neo4j

    export NEO4J_URI=bolt://localhost:7687
    export NEO4J_USERNAME=neo4j
    export NEO4J_PASSWORD=your_password

    python -m pytest tests/integration/test_graph_retrieval_integration.py -v
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

import pytest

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
from analyzer.retrieval.graph_retriever import GraphRetriever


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
def client():
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    username = os.environ.get("NEO4J_USERNAME", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD", "neo4j")
    database = os.environ.get("NEO4J_DATABASE", "neo4j")
    c = Neo4jClient(uri=uri, username=username, password=password, database=database)
    c.connect()
    yield c
    c.close()


@pytest.fixture(autouse=True)
def _clean(client):
    client.execute_query("MATCH (n) DETACH DELETE n")
    yield
    client.execute_query("MATCH (n) DETACH DELETE n")


def _loc(s=0, e=1):
    return SourceLocation(start_line=s, end_line=e)


def _make_id(fp, q):
    return hashlib.sha256(f"{fp}::{q}".encode()).hexdigest()[:16]


def _fn(fp, name, parent=None, calls=None):
    fid = _make_id(fp, f"{parent}.{name}" if parent else name)
    etype = EntityType.METHOD if parent else EntityType.FUNCTION
    return CodeFunction(id=fid, entity_type=etype, name=name, file_path=fp,
                        location=_loc(), parent_class=parent, calls=calls or [])


def _cls(fp, name, parents=None, methods=None):
    return CodeClass(id=_make_id(fp, name), name=name, file_path=fp,
                     location=_loc(), parent_classes=parents or [],
                     methods=methods or [])


def _rf(fp, language="python", classes=None, functions=None):
    return RepositoryFile(id=hashlib.md5(fp.encode()).hexdigest(),
                          file_path=fp, language=language,
                          classes=classes or [], functions=functions or [])


def _resolved_call(callee_name, target_id):
    return Call(callee_name=callee_name, target_id=target_id,
                target_name=callee_name, resolution_status=ResolutionStatus.RESOLVED,
                location=_loc())


# ---------------------------------------------------------------------------
# Helpers to populate graph
# ---------------------------------------------------------------------------


def _populate(client, repo_id="test_repo"):
    """Build a small graph: Animal←Dog, calc←process, file nodes."""
    # Two files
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

    GraphSchema(client).apply()
    builder = GraphBuilder(client)
    builder.build(repo_id, "test_repo", [rf_utils, rf_animals, rf_main])
    return {
        "calc": calc, "speak": speak, "bark": bark,
        "animal_cls": animal_cls, "dog_cls": dog_cls,
        "process": process,
        "rf_utils": rf_utils, "rf_animals": rf_animals, "rf_main": rf_main,
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@neo4j_available
def test_get_file_returns_node(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    f = retriever.get_file(data["rf_utils"].id)
    assert f is not None
    assert f.file_path == "/repo/utils.py"
    assert f.language == "python"


@neo4j_available
def test_get_function_returns_node(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    fn = retriever.get_function(data["calc"].id)
    assert fn is not None
    assert fn.name == "calculate"


@neo4j_available
def test_get_class_returns_node(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    cls = retriever.get_class(data["dog_cls"].id)
    assert cls is not None
    assert cls.name == "Dog"


@neo4j_available
def test_get_method_returns_node(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    m = retriever.get_method(data["bark"].id)
    assert m is not None
    assert m.name == "bark"
    assert m.parent_class == "Dog"


@neo4j_available
def test_get_file_definitions(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    defs = retriever.get_file_definitions(data["rf_utils"].id)
    names = {e.name for e in defs}
    assert "calculate" in names


@neo4j_available
def test_get_class_methods(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    methods = retriever.get_class_methods(data["dog_cls"].id)
    names = {m.name for m in methods}
    assert "bark" in names


@neo4j_available
def test_get_class_parents(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    parents = retriever.get_class_parents(data["dog_cls"].id)
    names = {p.name for p in parents}
    assert "Animal" in names


@neo4j_available
def test_get_class_children(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    children = retriever.get_class_children(data["animal_cls"].id)
    names = {c.name for c in children}
    assert "Dog" in names


@neo4j_available
def test_get_callers(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    callers = retriever.get_callers(data["calc"].id)
    names = {e.name for e in callers}
    assert "process" in names


@neo4j_available
def test_get_callees(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    callees = retriever.get_callees(data["process"].id)
    names = {e.name for e in callees}
    assert "calculate" in callees or any(e.name == "calculate" for e in callees)


@neo4j_available
def test_find_entities_by_name(client):
    _populate(client)
    retriever = GraphRetriever(client)
    results = retriever.find_entities_by_name("bark")
    assert len(results) == 1
    assert results[0].name == "bark"


@neo4j_available
def test_search_code_entities_partial(client):
    _populate(client)
    retriever = GraphRetriever(client)
    results = retriever.search_code_entities("calc")
    names = {e.name for e in results}
    assert "calculate" in names


@neo4j_available
def test_get_code_context_method(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    ctx = retriever.get_code_context(data["bark"].id)
    assert ctx.entity is not None
    assert ctx.entity.name == "bark"
    assert ctx.file is not None
    assert ctx.parent_class is not None
    assert ctx.parent_class.name == "Dog"


@neo4j_available
def test_get_code_context_class(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    ctx = retriever.get_code_context(data["dog_cls"].id)
    assert ctx.entity.name == "Dog"
    method_names = {m.name for m in ctx.methods}
    assert "bark" in method_names
    parent_names = {p.name for p in ctx.parents}
    assert "Animal" in parent_names


@neo4j_available
def test_get_code_context_unknown(client):
    retriever = GraphRetriever(client)
    ctx = retriever.get_code_context("does_not_exist")
    assert ctx.entity is None


@neo4j_available
def test_get_code_context_to_dict(client):
    data = _populate(client)
    retriever = GraphRetriever(client)
    ctx = retriever.get_code_context(data["bark"].id)
    d = ctx.to_dict()
    assert isinstance(d, dict)
    assert "entity" in d
    assert "file" in d
    assert "class" in d
    assert d["entity"]["name"] == "bark"


@neo4j_available
def test_get_files_in_repository(client):
    data = _populate(client, repo_id="ri_test")
    retriever = GraphRetriever(client)
    files = retriever.get_files_in_repository("ri_test")
    fps = {f.file_path for f in files}
    assert "/repo/utils.py" in fps
    assert "/repo/animals.py" in fps
    assert "/repo/main.py" in fps
