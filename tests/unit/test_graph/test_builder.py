"""
Unit tests for GraphBuilder and build_repository_graph().

No real Neo4j server is needed.  The Neo4jClient is replaced by a
RecordingClient that captures every (query, params) pair so tests can
inspect what Cypher was sent without executing anything.

Covered scenarios
-----------------
N1  empty repository → Repository node created, zero file/class/function/method nodes
N2  single file with one class and one method
N3  single file with one module-level function
N4  multiple files
N5  CALLS relationship created when call is resolved
N6  CALLS relationship NOT created when call is unresolved
N7  CALLS relationship NOT created when call is ambiguous
N8  INHERITS relationship created when parent class exists
N9  INHERITS relationship NOT created when parent class missing from graph
N10 MERGE semantics — duplicate entity ids appear in queries but only once each
N11 original RepositoryFile objects are not mutated by build_repository_graph
N12 statistics are accurate
N13 methods are wired to both File (DEFINES) and Class (CONTAINS)
N14 build_repository_graph auto-generates repository_id when not supplied
N15 build_repository_graph accepts explicit repository_id
N16 GraphSchema.apply() issues constraint + index queries
"""

import hashlib
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import MagicMock, patch

import pytest

HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent.parent
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

from analyzer.graph.builder import GraphBuilder, GraphStats, build_repository_graph, _make_id
from analyzer.graph.schema import (
    LABEL_CLASS,
    LABEL_FILE,
    LABEL_FUNCTION,
    LABEL_METHOD,
    LABEL_REPOSITORY,
    REL_CALLS,
    REL_CONTAINS,
    REL_DEFINES,
    REL_INHERITS,
    CONSTRAINT_STATEMENTS,
    INDEX_STATEMENTS,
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
# Recording client (no real Neo4j)
# ---------------------------------------------------------------------------


class RecordingClient:
    """Fake Neo4jClient that records every (query, params) call."""

    def __init__(self):
        self.calls: List[Tuple[str, Dict[str, Any]]] = []

    def execute_query(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        self.calls.append((query, parameters or {}))
        # For _merge_inherits_rel we need to return a truthy count
        # so that INHERITS stats increment correctly.
        if "MERGE" in query and REL_INHERITS in query:
            return [{"created": 1}]
        return []

    def execute_read(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        self.calls.append((query, parameters or {}))
        return []

    def queries_containing(self, fragment: str) -> List[Tuple[str, Dict]]:
        return [(q, p) for q, p in self.calls if fragment in q]

    def params_for(self, fragment: str) -> List[Dict[str, Any]]:
        return [p for q, p in self.calls if fragment in q]


# ---------------------------------------------------------------------------
# CIM construction helpers  (mirrors test_resolver.py helpers)
# ---------------------------------------------------------------------------


def _loc(start=0, end=1):
    return SourceLocation(start_line=start, end_line=end)


def _make_cim_id(file_path: str, qualified: str) -> str:
    return hashlib.sha256(f"{file_path}::{qualified}".encode()).hexdigest()[:16]


def _fn(file_path, name, parent_class=None, calls=None):
    if parent_class:
        fid = _make_cim_id(file_path, f"{parent_class}.{name}")
        etype = EntityType.METHOD
    else:
        fid = _make_cim_id(file_path, name)
        etype = EntityType.FUNCTION
    return CodeFunction(
        id=fid,
        entity_type=etype,
        name=name,
        file_path=file_path,
        location=_loc(),
        parent_class=parent_class,
        calls=calls or [],
    )


def _cls(file_path, name, parents=None, methods=None):
    cid = _make_cim_id(file_path, name)
    return CodeClass(
        id=cid,
        name=name,
        file_path=file_path,
        location=_loc(),
        parent_classes=parents or [],
        methods=methods or [],
    )


def _rf(file_path, language="python", classes=None, functions=None, imports=None):
    return RepositoryFile(
        id=hashlib.md5(file_path.encode()).hexdigest(),
        file_path=file_path,
        language=language,
        classes=classes or [],
        functions=functions or [],
        imports=imports or [],
    )


def _resolved_call(callee_name, target_id, target_name, caller_name=None):
    return Call(
        callee_name=callee_name,
        caller_name=caller_name,
        location=_loc(),
        target_id=target_id,
        target_name=target_name,
        resolution_status=ResolutionStatus.RESOLVED,
    )


def _unresolved_call(callee_name, caller_name=None):
    return Call(
        callee_name=callee_name,
        caller_name=caller_name,
        location=_loc(),
        resolution_status=ResolutionStatus.UNRESOLVED,
    )


def _ambiguous_call(callee_name, caller_name=None):
    return Call(
        callee_name=callee_name,
        caller_name=caller_name,
        location=_loc(),
        resolution_status=ResolutionStatus.AMBIGUOUS,
    )


def _builder():
    client = RecordingClient()
    return GraphBuilder(client), client


# ===========================================================================
# N1 — empty repository
# ===========================================================================


def test_n1_empty_repo_creates_repository_node():
    builder, client = _builder()
    stats = builder.build("repo_id_001", "my_repo", [])
    repo_queries = client.queries_containing(LABEL_REPOSITORY)
    assert len(repo_queries) >= 1
    # The repository node query must contain the id
    params = client.params_for(LABEL_REPOSITORY)
    assert any(p.get("id") == "repo_id_001" for p in params)


def test_n1_empty_repo_zero_files():
    builder, _ = _builder()
    stats = builder.build("r", "repo", [])
    assert stats.files_processed == 0
    assert stats.classes == 0
    assert stats.functions == 0
    assert stats.methods == 0


def test_n1_empty_repo_zero_calls():
    builder, _ = _builder()
    stats = builder.build("r", "repo", [])
    assert stats.calls_resolved == 0
    assert stats.calls_unresolved == 0


# ===========================================================================
# N2 — single file with one class and one method
# ===========================================================================


def test_n2_file_node_created():
    method = _fn("/repo/Dog.py", "bark", parent_class="Dog")
    dog_cls = _cls("/repo/Dog.py", "Dog", methods=[method])
    rf = _rf("/repo/Dog.py", classes=[dog_cls])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    file_params = client.params_for(LABEL_FILE)
    assert any(p.get("id") == rf.id for p in file_params)


def test_n2_class_node_created():
    method = _fn("/repo/Dog.py", "bark", parent_class="Dog")
    dog_cls = _cls("/repo/Dog.py", "Dog", methods=[method])
    rf = _rf("/repo/Dog.py", classes=[dog_cls])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    class_params = client.params_for(LABEL_CLASS)
    assert any(p.get("id") == dog_cls.id for p in class_params)
    assert any(p.get("name") == "Dog" for p in class_params)


def test_n2_method_node_created():
    method = _fn("/repo/Dog.py", "bark", parent_class="Dog")
    dog_cls = _cls("/repo/Dog.py", "Dog", methods=[method])
    rf = _rf("/repo/Dog.py", classes=[dog_cls])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    method_params = client.params_for(LABEL_METHOD)
    assert any(p.get("id") == method.id for p in method_params)
    assert any(p.get("name") == "bark" for p in method_params)


def test_n2_stats_one_class_one_method():
    method = _fn("/repo/Dog.py", "bark", parent_class="Dog")
    dog_cls = _cls("/repo/Dog.py", "Dog", methods=[method])
    rf = _rf("/repo/Dog.py", classes=[dog_cls])

    builder, _ = _builder()
    stats = builder.build("r", "repo", [rf])

    assert stats.files_processed == 1
    assert stats.classes == 1
    assert stats.methods == 1
    assert stats.functions == 0


# ===========================================================================
# N3 — single file with a module-level function
# ===========================================================================


def test_n3_function_node_created():
    fn = _fn("/repo/utils.py", "calculate")
    rf = _rf("/repo/utils.py", functions=[fn])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    fn_params = client.params_for(LABEL_FUNCTION)
    assert any(p.get("id") == fn.id for p in fn_params)
    assert any(p.get("name") == "calculate" for p in fn_params)


def test_n3_stats_one_function():
    fn = _fn("/repo/utils.py", "calculate")
    rf = _rf("/repo/utils.py", functions=[fn])

    builder, _ = _builder()
    stats = builder.build("r", "repo", [rf])

    assert stats.functions == 1
    assert stats.methods == 0
    assert stats.classes == 0


# ===========================================================================
# N4 — multiple files
# ===========================================================================


def test_n4_multiple_files_all_processed():
    fn1 = _fn("/repo/a.py", "alpha")
    fn2 = _fn("/repo/b.py", "beta")
    rf1 = _rf("/repo/a.py", functions=[fn1])
    rf2 = _rf("/repo/b.py", functions=[fn2])

    builder, client = _builder()
    stats = builder.build("r", "repo", [rf1, rf2])

    assert stats.files_processed == 2
    assert stats.functions == 2

    fn_params = client.params_for(LABEL_FUNCTION)
    ids = {p.get("id") for p in fn_params}
    assert fn1.id in ids
    assert fn2.id in ids


def test_n4_repository_contains_multiple_files():
    rf1 = _rf("/repo/a.py", functions=[_fn("/repo/a.py", "f1")])
    rf2 = _rf("/repo/b.py", functions=[_fn("/repo/b.py", "f2")])

    builder, client = _builder()
    builder.build("r", "repo", [rf1, rf2])

    # Both files must be linked to the repository
    file_queries = client.queries_containing(REL_CONTAINS)
    file_params = [p for _, p in file_queries]
    repo_ids = {p.get("repo_id") for p in file_params if "repo_id" in p}
    assert "r" in repo_ids


# ===========================================================================
# N5 — CALLS relationship created for resolved call
# ===========================================================================


def test_n5_calls_relationship_for_resolved_call():
    callee = _fn("/repo/utils.py", "helper")
    caller_fn = _fn(
        "/repo/main.py", "run",
        calls=[_resolved_call("helper", callee.id, "helper")],
    )
    rf_utils = _rf("/repo/utils.py", functions=[callee])
    rf_main = _rf("/repo/main.py", functions=[caller_fn])

    builder, client = _builder()
    builder.build("r", "repo", [rf_utils, rf_main])

    calls_queries = client.queries_containing(REL_CALLS)
    assert len(calls_queries) >= 1
    call_params = [p for _, p in calls_queries]
    assert any(
        p.get("caller_id") == caller_fn.id and p.get("callee_id") == callee.id
        for p in call_params
    )


def test_n5_stats_calls_resolved_count():
    callee = _fn("/repo/utils.py", "helper")
    caller_fn = _fn(
        "/repo/main.py", "run",
        calls=[
            _resolved_call("helper", callee.id, "helper"),
            _resolved_call("helper", callee.id, "helper"),
        ],
    )
    rf_utils = _rf("/repo/utils.py", functions=[callee])
    rf_main = _rf("/repo/main.py", functions=[caller_fn])

    builder, _ = _builder()
    stats = builder.build("r", "repo", [rf_utils, rf_main])

    assert stats.calls_resolved == 2


# ===========================================================================
# N6 — unresolved calls skipped
# ===========================================================================


def test_n6_unresolved_call_no_calls_relationship():
    caller_fn = _fn(
        "/repo/main.py", "run",
        calls=[_unresolved_call("ghost")],
    )
    rf = _rf("/repo/main.py", functions=[caller_fn])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    calls_queries = client.queries_containing(REL_CALLS)
    assert len(calls_queries) == 0


def test_n6_unresolved_counted_in_stats():
    caller_fn = _fn(
        "/repo/main.py", "run",
        calls=[_unresolved_call("ghost"), _unresolved_call("phantom")],
    )
    rf = _rf("/repo/main.py", functions=[caller_fn])

    builder, _ = _builder()
    stats = builder.build("r", "repo", [rf])

    assert stats.calls_unresolved == 2
    assert stats.calls_resolved == 0


# ===========================================================================
# N7 — ambiguous calls also skipped
# ===========================================================================


def test_n7_ambiguous_call_no_calls_relationship():
    caller_fn = _fn(
        "/repo/main.py", "run",
        calls=[_ambiguous_call("helper")],
    )
    rf = _rf("/repo/main.py", functions=[caller_fn])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    calls_queries = client.queries_containing(REL_CALLS)
    assert len(calls_queries) == 0


def test_n7_ambiguous_counted_as_unresolved_in_stats():
    caller_fn = _fn(
        "/repo/main.py", "run",
        calls=[_ambiguous_call("helper")],
    )
    rf = _rf("/repo/main.py", functions=[caller_fn])

    builder, _ = _builder()
    stats = builder.build("r", "repo", [rf])

    assert stats.calls_unresolved == 1


# ===========================================================================
# N8 — INHERITS relationship created when parent class exists
# ===========================================================================


def test_n8_inherits_relationship_created():
    animal_cls = _cls("/repo/animals.py", "Animal")
    dog_cls = _cls("/repo/animals.py", "Dog", parents=["Animal"])
    rf = _rf("/repo/animals.py", classes=[animal_cls, dog_cls])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    inherits_queries = client.queries_containing(REL_INHERITS)
    assert len(inherits_queries) >= 1
    params = [p for _, p in inherits_queries]
    assert any(
        p.get("child_id") == dog_cls.id and p.get("parent_name") == "Animal"
        for p in params
    )


def test_n8_inherits_counted_in_stats():
    animal_cls = _cls("/repo/a.py", "Animal")
    dog_cls = _cls("/repo/a.py", "Dog", parents=["Animal"])
    rf = _rf("/repo/a.py", classes=[animal_cls, dog_cls])

    builder, _ = _builder()
    stats = builder.build("r", "repo", [rf])

    assert stats.inheritance_relationships == 1


def test_n8_multiple_parents_counted():
    """Dog inherits from Animal AND implements Runnable — two relationships."""
    animal_cls = _cls("/repo/a.java", "Animal")
    runnable_cls = _cls("/repo/a.java", "Runnable")
    dog_cls = _cls("/repo/a.java", "Dog", parents=["Animal", "Runnable"])
    rf = _rf("/repo/a.java", language="java", classes=[animal_cls, runnable_cls, dog_cls])

    builder, _ = _builder()
    stats = builder.build("r", "repo", [rf])

    assert stats.inheritance_relationships == 2


# ===========================================================================
# N9 — INHERITS skipped when parent class not in graph
# ===========================================================================


def test_n9_inherits_skipped_when_parent_missing():
    """Dog extends JDK type not indexed → no INHERITS relationship."""
    dog_cls = _cls("/repo/a.java", "Dog", parents=["Runnable"])
    rf = _rf("/repo/a.java", language="java", classes=[dog_cls])

    # Override RecordingClient so INHERITS queries return count=0
    class NoParentClient(RecordingClient):
        def execute_query(self, query, parameters=None):
            self.calls.append((query, parameters or {}))
            if REL_INHERITS in query:
                return [{"created": 0}]
            return []

    client = NoParentClient()
    builder = GraphBuilder(client)
    stats = builder.build("r", "repo", [rf])

    assert stats.inheritance_relationships == 0


# ===========================================================================
# N10 — MERGE idempotency: same entity appears only in MERGE queries
# ===========================================================================


def test_n10_merge_used_for_nodes():
    fn = _fn("/repo/utils.py", "calc")
    rf = _rf("/repo/utils.py", functions=[fn])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    fn_queries = client.queries_containing(LABEL_FUNCTION)
    assert all("MERGE" in q for q, _ in fn_queries)


def test_n10_merge_used_for_repository():
    builder, client = _builder()
    builder.build("r", "repo", [])

    repo_queries = client.queries_containing(LABEL_REPOSITORY)
    assert all("MERGE" in q for q, _ in repo_queries)


def test_n10_merge_used_for_class():
    cls = _cls("/repo/a.py", "MyClass")
    rf = _rf("/repo/a.py", classes=[cls])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    class_queries = client.queries_containing(LABEL_CLASS)
    assert all("MERGE" in q for q, _ in class_queries)


# ===========================================================================
# N11 — original RepositoryFile objects not mutated
# ===========================================================================


def test_n11_original_files_not_mutated():
    caller = _fn("/repo/main.py", "run", calls=[_unresolved_call("ghost")])
    rf = _rf("/repo/main.py", functions=[caller])

    original_status = rf.functions[0].calls[0].resolution_status

    builder, _ = _builder()
    builder.build("r", "repo", [rf])

    assert rf.functions[0].calls[0].resolution_status == original_status
    assert rf.functions[0].calls[0].target_id is None


# ===========================================================================
# N12 — statistics accuracy
# ===========================================================================


def test_n12_stats_comprehensive():
    """Two classes, three methods, two functions, mixed calls."""
    bark = _fn("/r/a.py", "bark", parent_class="Dog",
               calls=[_resolved_call("speak", "xxxx", "Animal.speak"),
                      _unresolved_call("run")])
    speak = _fn("/r/a.py", "speak", parent_class="Animal")
    dog_cls = _cls("/r/a.py", "Dog", parents=["Animal"], methods=[bark])
    animal_cls = _cls("/r/a.py", "Animal", methods=[speak])

    calc = _fn("/r/utils.py", "calc")
    fmt = _fn("/r/utils.py", "fmt",
              calls=[_resolved_call("calc", calc.id, "calc")])

    rf_a = _rf("/r/a.py", classes=[animal_cls, dog_cls])
    rf_utils = _rf("/r/utils.py", functions=[calc, fmt])

    builder, _ = _builder()
    stats = builder.build("r", "repo", [rf_a, rf_utils])

    assert stats.files_processed == 2
    assert stats.classes == 2
    assert stats.methods == 2
    assert stats.functions == 2
    assert stats.calls_resolved == 2  # bark→speak + fmt→calc
    assert stats.calls_unresolved == 1  # bark→run


# ===========================================================================
# N13 — method wired to File (DEFINES) and Class (CONTAINS)
# ===========================================================================


def test_n13_method_defines_and_contains():
    method = _fn("/repo/Dog.py", "bark", parent_class="Dog")
    dog_cls = _cls("/repo/Dog.py", "Dog", methods=[method])
    rf = _rf("/repo/Dog.py", classes=[dog_cls])

    builder, client = _builder()
    builder.build("r", "repo", [rf])

    # Method query must mention both DEFINES and CONTAINS
    method_queries = client.queries_containing(LABEL_METHOD)
    combined_query = " ".join(q for q, _ in method_queries)
    assert REL_DEFINES in combined_query
    assert REL_CONTAINS in combined_query


# ===========================================================================
# N14 — build_repository_graph auto-generates repository_id
# ===========================================================================


def test_n14_auto_generated_repo_id():
    fn = _fn("/repo/utils.py", "calc")
    rf = _rf("/repo/utils.py", functions=[fn])

    client = RecordingClient()
    with patch(
        "analyzer.graph.builder.resolve_repository",
        return_value=[rf],
    ):
        stats = build_repository_graph(
            repository_files=[rf],
            repository_name="my_repo",
            client=client,
        )

    expected_id = hashlib.sha256("my_repo".encode()).hexdigest()
    repo_params = client.params_for(LABEL_REPOSITORY)
    assert any(p.get("id") == expected_id for p in repo_params)


# ===========================================================================
# N15 — build_repository_graph accepts explicit repository_id
# ===========================================================================


def test_n15_explicit_repo_id():
    fn = _fn("/repo/utils.py", "calc")
    rf = _rf("/repo/utils.py", functions=[fn])

    client = RecordingClient()
    with patch(
        "analyzer.graph.builder.resolve_repository",
        return_value=[rf],
    ):
        build_repository_graph(
            repository_files=[rf],
            repository_name="my_repo",
            client=client,
            repository_id="explicit_id_123",
        )

    repo_params = client.params_for(LABEL_REPOSITORY)
    assert any(p.get("id") == "explicit_id_123" for p in repo_params)


def test_n15_build_repository_graph_calls_resolve():
    """build_repository_graph must call resolve_repository on raw files."""
    fn = _fn("/repo/utils.py", "calc")
    rf = _rf("/repo/utils.py", functions=[fn])

    client = RecordingClient()
    with patch(
        "analyzer.graph.builder.resolve_repository",
        return_value=[rf],
    ) as mock_resolve:
        build_repository_graph(
            repository_files=[rf],
            repository_name="repo",
            client=client,
        )
    mock_resolve.assert_called_once_with([rf])


# ===========================================================================
# N16 — GraphSchema.apply() issues all constraint + index queries
# ===========================================================================


def test_n16_schema_apply_issues_constraints():
    client = RecordingClient()
    schema = GraphSchema(client)
    schema.apply()

    issued = [q for q, _ in client.calls]
    for stmt in CONSTRAINT_STATEMENTS:
        assert any(stmt in q or q in stmt for q in issued), \
            f"Constraint not issued: {stmt[:60]}"


def test_n16_schema_apply_issues_indexes():
    client = RecordingClient()
    schema = GraphSchema(client)
    schema.apply()

    issued = [q for q, _ in client.calls]
    for stmt in INDEX_STATEMENTS:
        assert any(stmt in q or q in stmt for q in issued), \
            f"Index not issued: {stmt[:60]}"


def test_n16_schema_apply_total_query_count():
    """Total number of DDL queries == constraints + indexes."""
    client = RecordingClient()
    schema = GraphSchema(client)
    schema.apply()
    expected = len(CONSTRAINT_STATEMENTS) + len(INDEX_STATEMENTS)
    assert len(client.calls) == expected


# ===========================================================================
# _make_id helper matches extractor formula
# ===========================================================================


def test_make_id_matches_extractor_formula():
    expected = hashlib.sha256("/repo/Dog.py::Dog.bark".encode()).hexdigest()[:16]
    assert _make_id("/repo/Dog.py", "Dog.bark") == expected


# ===========================================================================
# GraphStats defaults
# ===========================================================================


def test_graph_stats_defaults():
    s = GraphStats()
    assert s.files_processed == 0
    assert s.classes == 0
    assert s.functions == 0
    assert s.methods == 0
    assert s.calls_resolved == 0
    assert s.calls_unresolved == 0
    assert s.inheritance_relationships == 0
