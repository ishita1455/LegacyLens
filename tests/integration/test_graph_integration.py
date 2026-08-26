"""
Integration tests for the Neo4j graph builder.

These tests require a running Neo4j instance.  They are automatically
skipped when Neo4j is not reachable so the CI suite stays green without
a database.

To run locally::

    # 1. Start Neo4j (e.g. via docker-compose)
    docker compose up -d neo4j

    # 2. Export connection settings
    export NEO4J_URI=bolt://localhost:7687
    export NEO4J_USERNAME=neo4j
    export NEO4J_PASSWORD=your_password

    # 3. Run only integration tests
    python -m pytest tests/integration/ -v

Environment variables used
--------------------------
NEO4J_URI        (default: bolt://localhost:7687)
NEO4J_USERNAME   (default: neo4j)
NEO4J_PASSWORD   (default: neo4j)
NEO4J_DATABASE   (default: neo4j)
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

from analyzer.graph.builder import GraphBuilder, build_repository_graph
from analyzer.graph.neo4j_client import Neo4jClient
from analyzer.graph.schema import (
    LABEL_CLASS,
    LABEL_FILE,
    LABEL_FUNCTION,
    LABEL_METHOD,
    LABEL_REPOSITORY,
    GraphSchema,
)
from analyzer.models.code_intelligence import (
    Call,
    CodeClass,
    CodeFunction,
    EntityType,
    Import,
    RepositoryFile,
    ResolutionStatus,
    SourceLocation,
)


# ---------------------------------------------------------------------------
# Skip fixture — skips all tests in this module if Neo4j is unreachable
# ---------------------------------------------------------------------------


def _neo4j_available() -> bool:
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    username = os.environ.get("NEO4J_USERNAME", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD", "neo4j")
    try:
        client = Neo4jClient(uri=uri, username=username, password=password)
        client.connect()
        client.verify_connectivity()
        client.close()
        return True
    except Exception:
        return False


neo4j_available = pytest.mark.skipif(
    not _neo4j_available(),
    reason="Neo4j is not reachable — set NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD to run integration tests",
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def client():
    """A connected Neo4jClient for the duration of the module."""
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    username = os.environ.get("NEO4J_USERNAME", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD", "neo4j")
    database = os.environ.get("NEO4J_DATABASE", "neo4j")
    c = Neo4jClient(uri=uri, username=username, password=password, database=database)
    c.connect()
    yield c
    c.close()


@pytest.fixture(autouse=True)
def _clean_graph(client):
    """Wipe the graph before every integration test for isolation."""
    client.execute_query("MATCH (n) DETACH DELETE n")
    yield
    client.execute_query("MATCH (n) DETACH DELETE n")


def _loc(start=0, end=1):
    return SourceLocation(start_line=start, end_line=end)


def _make_id(file_path: str, qualified: str) -> str:
    return hashlib.sha256(f"{file_path}::{qualified}".encode()).hexdigest()[:16]


def _fn(file_path, name, parent_class=None, calls=None):
    if parent_class:
        fid = _make_id(file_path, f"{parent_class}.{name}")
        etype = EntityType.METHOD
    else:
        fid = _make_id(file_path, name)
        etype = EntityType.FUNCTION
    return CodeFunction(
        id=fid, entity_type=etype, name=name, file_path=file_path,
        location=_loc(), parent_class=parent_class, calls=calls or [],
    )


def _cls(file_path, name, parents=None, methods=None):
    cid = _make_id(file_path, name)
    return CodeClass(
        id=cid, name=name, file_path=file_path, location=_loc(),
        parent_classes=parents or [], methods=methods or [],
    )


def _rf(file_path, language="python", classes=None, functions=None):
    return RepositoryFile(
        id=hashlib.md5(file_path.encode()).hexdigest(),
        file_path=file_path, language=language,
        classes=classes or [], functions=functions or [],
    )


def _resolved_call(callee_name, target_id, target_name):
    return Call(
        callee_name=callee_name, location=_loc(),
        target_id=target_id, target_name=target_name,
        resolution_status=ResolutionStatus.RESOLVED,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@neo4j_available
def test_schema_apply(client):
    """GraphSchema.apply() must not raise on a live database."""
    schema = GraphSchema(client)
    schema.apply()  # idempotent — safe to call multiple times
    schema.apply()


@neo4j_available
def test_repository_node_created(client):
    builder = GraphBuilder(client)
    builder.build("repo_001", "test_repo", [])

    rows = client.execute_read(
        f"MATCH (r:{LABEL_REPOSITORY} {{id: $id}}) RETURN r.name AS name",
        {"id": "repo_001"},
    )
    assert len(rows) == 1
    assert rows[0]["name"] == "test_repo"


@neo4j_available
def test_file_node_created(client):
    fn = _fn("/repo/utils.py", "calc")
    rf = _rf("/repo/utils.py", functions=[fn])

    builder = GraphBuilder(client)
    builder.build("repo_001", "repo", [rf])

    rows = client.execute_read(
        f"MATCH (f:{LABEL_FILE} {{id: $id}}) RETURN f.file_path AS fp",
        {"id": rf.id},
    )
    assert len(rows) == 1
    assert rows[0]["fp"] == "/repo/utils.py"


@neo4j_available
def test_function_node_created(client):
    fn = _fn("/repo/utils.py", "calc")
    rf = _rf("/repo/utils.py", functions=[fn])

    GraphBuilder(client).build("r", "repo", [rf])

    rows = client.execute_read(
        f"MATCH (f:{LABEL_FUNCTION} {{id: $id}}) RETURN f.name AS name",
        {"id": fn.id},
    )
    assert rows[0]["name"] == "calc"


@neo4j_available
def test_class_and_method_nodes_created(client):
    method = _fn("/repo/Dog.py", "bark", parent_class="Dog")
    dog = _cls("/repo/Dog.py", "Dog", methods=[method])
    rf = _rf("/repo/Dog.py", classes=[dog])

    GraphBuilder(client).build("r", "repo", [rf])

    cls_rows = client.execute_read(
        f"MATCH (c:{LABEL_CLASS} {{id: $id}}) RETURN c.name AS n",
        {"id": dog.id},
    )
    assert cls_rows[0]["n"] == "Dog"

    m_rows = client.execute_read(
        f"MATCH (m:{LABEL_METHOD} {{id: $id}}) RETURN m.name AS n",
        {"id": method.id},
    )
    assert m_rows[0]["n"] == "bark"


@neo4j_available
def test_calls_relationship_created(client):
    callee = _fn("/repo/utils.py", "helper")
    caller = _fn("/repo/main.py", "run",
                 calls=[_resolved_call("helper", callee.id, "helper")])
    rf_utils = _rf("/repo/utils.py", functions=[callee])
    rf_main = _rf("/repo/main.py", functions=[caller])

    GraphBuilder(client).build("r", "repo", [rf_utils, rf_main])

    rows = client.execute_read(
        "MATCH (a)-[:CALLS]->(b) WHERE a.id = $cid RETURN b.name AS n",
        {"cid": caller.id},
    )
    assert len(rows) == 1
    assert rows[0]["n"] == "helper"


@neo4j_available
def test_unresolved_call_no_edge(client):
    caller = _fn("/repo/main.py", "run",
                 calls=[Call(callee_name="ghost", resolution_status=ResolutionStatus.UNRESOLVED)])
    rf = _rf("/repo/main.py", functions=[caller])

    GraphBuilder(client).build("r", "repo", [rf])

    rows = client.execute_read(
        "MATCH ()-[:CALLS]->() RETURN count(*) AS c"
    )
    assert rows[0]["c"] == 0


@neo4j_available
def test_inherits_relationship_created(client):
    animal = _cls("/repo/a.py", "Animal")
    dog = _cls("/repo/a.py", "Dog", parents=["Animal"])
    rf = _rf("/repo/a.py", classes=[animal, dog])

    GraphBuilder(client).build("r", "repo", [rf])

    rows = client.execute_read(
        "MATCH (d:Class {name:'Dog'})-[:INHERITS]->(a:Class {name:'Animal'}) "
        "RETURN count(*) AS c"
    )
    assert rows[0]["c"] == 1


@neo4j_available
def test_idempotent_build(client):
    """Running build twice produces the same graph (no duplicates)."""
    fn = _fn("/repo/utils.py", "calc")
    rf = _rf("/repo/utils.py", functions=[fn])
    b = GraphBuilder(client)
    b.build("r", "repo", [rf])
    b.build("r", "repo", [rf])

    rows = client.execute_read(
        f"MATCH (f:{LABEL_FUNCTION} {{name:'calc'}}) RETURN count(f) AS c"
    )
    assert rows[0]["c"] == 1


@neo4j_available
def test_build_repository_graph_end_to_end(client):
    """
    Use build_repository_graph() with real extraction so calls go through
    the resolver, then verify the graph is populated correctly.
    """
    from analyzer.extraction.python_extractor import extract_python
    from analyzer.parsers.python.parser import parse_python

    utils_src = b"def calculate(x, y):\n    return x + y\n"
    main_src = (
        b"from utils import calculate\n"
        b"def process():\n"
        b"    return calculate(1, 2)\n"
    )

    pr_utils = parse_python(utils_src)
    rf_utils = extract_python(pr_utils, file_path="/repo/utils.py", file_id="utils_id")

    pr_main = parse_python(main_src)
    rf_main = extract_python(pr_main, file_path="/repo/main.py", file_id="main_id")

    stats = build_repository_graph(
        repository_files=[rf_utils, rf_main],
        repository_name="test_repo",
        client=client,
    )

    assert stats.files_processed == 2
    assert stats.functions >= 2
    # process() calls calculate() → should be resolved
    assert stats.calls_resolved >= 1

    # Verify CALLS edge exists in the graph
    rows = client.execute_read(
        "MATCH (caller)-[:CALLS]->(callee) "
        "WHERE caller.name = 'process' AND callee.name = 'calculate' "
        "RETURN count(*) AS c"
    )
    assert rows[0]["c"] == 1
