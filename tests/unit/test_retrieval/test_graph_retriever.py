"""
Unit tests for GraphRetriever.

No real Neo4j server required.  The client is replaced by a StubClient
that returns pre-programmed row lists for each (query, params) call,
allowing tests to be fully deterministic and server-free.

Covered scenarios
-----------------
R01  get_repository — found
R02  get_repository — not found (empty result)
R03  get_file — found / not found
R04  get_class — found / not found
R05  get_function — found / not found
R06  get_method — found / not found
R07  get_file_definitions — returns mixed labels
R08  get_files_in_repository
R09  get_class_methods
R10  get_class_parents
R11  get_class_children
R12  get_callers
R13  get_callees
R14  get_dependencies
R15  get_dependents
R16  get_related_code (depth clamping)
R17  get_entity_context — returns callers, callees, class sub-queries
R18  get_code_context for a Method
R19  get_code_context for a Function
R20  get_code_context for a Class
R21  get_code_context for unknown entity_id → empty CodeContext
R22  find_entity_by_name — found / not found
R23  find_entities_by_name — multiple results
R24  find_entities_in_file alias
R25  search_code_entities — partial name
R26  GraphEntity convenience properties
R27  CodeContext.to_dict() structure
R28  GraphRelationship fields
R29  all retriever queries use execute_read (never execute_query)
R30  queries are parameterised (no raw ids in query strings)
"""

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent.parent
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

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
)
from analyzer.retrieval.graph_retriever import (
    CodeContext,
    GraphEntity,
    GraphRelationship,
    GraphRetriever,
)


# ---------------------------------------------------------------------------
# StubClient
# ---------------------------------------------------------------------------


class StubClient:
    """Fake Neo4jClient.

    ``execute_read`` returns whatever rows have been pre-programmed via
    ``set_response(fragment, rows)``.  ``execute_query`` raises to catch
    accidental write calls from the retriever.
    """

    def __init__(self) -> None:
        self._responses: List[Tuple[str, List[Dict[str, Any]]]] = []
        self.read_calls: List[Tuple[str, Dict]] = []

    def set_response(self, fragment: str, rows: List[Dict[str, Any]]) -> None:
        """Register *rows* as the response whenever *fragment* appears in the query."""
        self._responses.append((fragment, rows))

    def execute_read(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        self.read_calls.append((query, parameters or {}))
        for fragment, rows in self._responses:
            if fragment in query:
                return rows
        return []

    def execute_query(self, query: str, parameters=None):
        raise AssertionError(
            f"GraphRetriever must NOT call execute_query (write transaction). "
            f"Query was: {query!r}"
        )

    def queries_containing(self, fragment: str) -> List[Tuple[str, Dict]]:
        return [(q, p) for q, p in self.read_calls if fragment in q]

    def last_params(self) -> Dict[str, Any]:
        if not self.read_calls:
            return {}
        return self.read_calls[-1][1]


# ---------------------------------------------------------------------------
# Sample row factories
# ---------------------------------------------------------------------------


def _repo_row(rid="repo1", name="my_repo") -> Dict:
    return {"id": rid, "name": name}


def _file_row(fid="file1", fp="/repo/utils.py", lang="python") -> Dict:
    return {"id": fid, "file_path": fp, "language": lang}


def _class_row(cid="cls1", name="Dog", fp="/repo/dog.py",
               sl=0, el=10) -> Dict:
    return {"id": cid, "name": name, "file_path": fp,
            "start_line": sl, "end_line": el}


def _fn_row(fid="fn1", name="calculate", fp="/repo/utils.py",
            sl=0, el=3, rt="int") -> Dict:
    return {"id": fid, "name": name, "file_path": fp,
            "start_line": sl, "end_line": el, "return_type": rt}


def _method_row(mid="m1", name="bark", fp="/repo/dog.py",
                pc="Dog", sl=2, el=5, rt="str") -> Dict:
    return {"id": mid, "name": name, "file_path": fp,
            "parent_class": pc, "start_line": sl, "end_line": el,
            "return_type": rt}


def _labelled_row(row: Dict, label: str) -> Dict:
    return {**row, "label": label}


def _make_retriever(responses: List[Tuple[str, List[Dict]]] = None) -> Tuple[GraphRetriever, StubClient]:
    client = StubClient()
    if responses:
        for frag, rows in responses:
            client.set_response(frag, rows)
    return GraphRetriever(client), client


# ===========================================================================
# R01/R02 — get_repository
# ===========================================================================


def test_r01_get_repository_found():
    retriever, _ = _make_retriever([
        (LABEL_REPOSITORY, [_repo_row("r1", "repo_name")]),
    ])
    entity = retriever.get_repository("r1")
    assert entity is not None
    assert entity.id == "r1"
    assert entity.label == LABEL_REPOSITORY
    assert entity.name == "repo_name"


def test_r02_get_repository_not_found():
    retriever, _ = _make_retriever()
    entity = retriever.get_repository("unknown")
    assert entity is None


# ===========================================================================
# R03 — get_file
# ===========================================================================


def test_r03_get_file_found():
    retriever, _ = _make_retriever([
        (LABEL_FILE, [_file_row("f1", "/repo/utils.py", "python")]),
    ])
    entity = retriever.get_file("f1")
    assert entity is not None
    assert entity.id == "f1"
    assert entity.label == LABEL_FILE
    assert entity.file_path == "/repo/utils.py"
    assert entity.language == "python"


def test_r03_get_file_not_found():
    retriever, _ = _make_retriever()
    assert retriever.get_file("missing") is None


# ===========================================================================
# R04 — get_class
# ===========================================================================


def test_r04_get_class_found():
    retriever, _ = _make_retriever([
        (LABEL_CLASS, [_class_row("c1", "Dog", "/repo/dog.py", 0, 10)]),
    ])
    entity = retriever.get_class("c1")
    assert entity is not None
    assert entity.id == "c1"
    assert entity.label == LABEL_CLASS
    assert entity.name == "Dog"
    assert entity.start_line == 0
    assert entity.end_line == 10


def test_r04_get_class_not_found():
    retriever, _ = _make_retriever()
    assert retriever.get_class("nope") is None


# ===========================================================================
# R05 — get_function
# ===========================================================================


def test_r05_get_function_found():
    retriever, _ = _make_retriever([
        (LABEL_FUNCTION, [_fn_row("fn1", "calculate", "/repo/utils.py", 0, 3, "int")]),
    ])
    entity = retriever.get_function("fn1")
    assert entity is not None
    assert entity.id == "fn1"
    assert entity.label == LABEL_FUNCTION
    assert entity.name == "calculate"
    assert entity.return_type == "int"


def test_r05_get_function_not_found():
    retriever, _ = _make_retriever()
    assert retriever.get_function("nope") is None


# ===========================================================================
# R06 — get_method
# ===========================================================================


def test_r06_get_method_found():
    retriever, _ = _make_retriever([
        (LABEL_METHOD, [_method_row("m1", "bark", "/repo/dog.py", "Dog", 2, 5, "str")]),
    ])
    entity = retriever.get_method("m1")
    assert entity is not None
    assert entity.id == "m1"
    assert entity.label == LABEL_METHOD
    assert entity.name == "bark"
    assert entity.parent_class == "Dog"
    assert entity.return_type == "str"


def test_r06_get_method_not_found():
    retriever, _ = _make_retriever()
    assert retriever.get_method("nope") is None


# ===========================================================================
# R07 — get_file_definitions (mixed labels)
# ===========================================================================


def test_r07_get_file_definitions_mixed_labels():
    rows = [
        _labelled_row(_class_row("c1", "Dog"), LABEL_CLASS),
        _labelled_row(_fn_row("f1", "helper"), LABEL_FUNCTION),
        _labelled_row(_method_row("m1", "bark"), LABEL_METHOD),
    ]
    retriever, _ = _make_retriever([(REL_DEFINES, rows)])
    defs = retriever.get_file_definitions("file1")

    assert len(defs) == 3
    labels = {e.label for e in defs}
    assert labels == {LABEL_CLASS, LABEL_FUNCTION, LABEL_METHOD}


def test_r07_get_file_definitions_empty():
    retriever, _ = _make_retriever()
    assert retriever.get_file_definitions("file_x") == []


def test_r07_get_file_definitions_passes_file_id():
    retriever, client = _make_retriever([(REL_DEFINES, [])])
    retriever.get_file_definitions("my_file_id")
    params = client.last_params()
    assert params.get("file_id") == "my_file_id"


# ===========================================================================
# R08 — get_files_in_repository
# ===========================================================================


def test_r08_get_files_in_repository():
    rows = [
        _file_row("f1", "/repo/a.py", "python"),
        _file_row("f2", "/repo/b.java", "java"),
    ]
    retriever, _ = _make_retriever([(LABEL_REPOSITORY, rows)])
    files = retriever.get_files_in_repository("repo1")
    assert len(files) == 2
    assert all(e.label == LABEL_FILE for e in files)
    fps = {e.file_path for e in files}
    assert "/repo/a.py" in fps
    assert "/repo/b.java" in fps


def test_r08_get_files_in_repository_empty():
    retriever, _ = _make_retriever()
    assert retriever.get_files_in_repository("repo_x") == []


# ===========================================================================
# R09 — get_class_methods
# ===========================================================================


def test_r09_get_class_methods():
    rows = [
        _method_row("m1", "bark"),
        _method_row("m2", "run"),
    ]
    retriever, _ = _make_retriever([(REL_CONTAINS, rows)])
    methods = retriever.get_class_methods("cls1")
    assert len(methods) == 2
    assert all(e.label == LABEL_METHOD for e in methods)
    names = {e.name for e in methods}
    assert names == {"bark", "run"}


def test_r09_get_class_methods_passes_class_id():
    retriever, client = _make_retriever([(REL_CONTAINS, [])])
    retriever.get_class_methods("my_class_id")
    params = client.last_params()
    assert params.get("class_id") == "my_class_id"


def test_r09_get_class_methods_empty():
    retriever, _ = _make_retriever()
    assert retriever.get_class_methods("cls_x") == []


# ===========================================================================
# R10 — get_class_parents
# ===========================================================================


def test_r10_get_class_parents():
    rows = [_class_row("p1", "Animal")]
    retriever, _ = _make_retriever([(REL_INHERITS, rows)])
    parents = retriever.get_class_parents("cls1")
    assert len(parents) == 1
    assert parents[0].name == "Animal"
    assert parents[0].label == LABEL_CLASS


def test_r10_get_class_parents_empty():
    retriever, _ = _make_retriever()
    assert retriever.get_class_parents("cls_x") == []


# ===========================================================================
# R11 — get_class_children
# ===========================================================================


def test_r11_get_class_children():
    rows = [
        _class_row("c1", "Dog"),
        _class_row("c2", "Cat"),
    ]
    retriever, _ = _make_retriever([(REL_INHERITS, rows)])
    children = retriever.get_class_children("parent_id")
    assert len(children) == 2
    names = {e.name for e in children}
    assert names == {"Dog", "Cat"}


def test_r11_get_class_children_empty():
    retriever, _ = _make_retriever()
    assert retriever.get_class_children("cls_x") == []


# ===========================================================================
# R12 — get_callers
# ===========================================================================


def test_r12_get_callers():
    rows = [_labelled_row(_fn_row("caller1", "process"), LABEL_FUNCTION)]
    retriever, _ = _make_retriever([(REL_CALLS, rows)])
    callers = retriever.get_callers("callee_id")
    assert len(callers) == 1
    assert callers[0].name == "process"
    assert callers[0].label == LABEL_FUNCTION


def test_r12_get_callers_passes_entity_id():
    retriever, client = _make_retriever([(REL_CALLS, [])])
    retriever.get_callers("my_entity")
    params = client.last_params()
    assert params.get("entity_id") == "my_entity"


def test_r12_get_callers_empty():
    retriever, _ = _make_retriever()
    assert retriever.get_callers("nobody_calls_me") == []


# ===========================================================================
# R13 — get_callees
# ===========================================================================


def test_r13_get_callees():
    rows = [_labelled_row(_method_row("m1", "bark"), LABEL_METHOD)]
    retriever, _ = _make_retriever([(REL_CALLS, rows)])
    callees = retriever.get_callees("caller_id")
    assert len(callees) == 1
    assert callees[0].name == "bark"
    assert callees[0].label == LABEL_METHOD


def test_r13_get_callees_empty():
    retriever, _ = _make_retriever()
    assert retriever.get_callees("caller_with_no_calls") == []


# ===========================================================================
# R14 — get_dependencies
# ===========================================================================


def test_r14_get_dependencies():
    rows = [
        _labelled_row(_fn_row("dep1", "alpha"), LABEL_FUNCTION),
        _labelled_row(_fn_row("dep2", "beta"), LABEL_FUNCTION),
    ]
    retriever, _ = _make_retriever([(REL_CALLS, rows)])
    deps = retriever.get_dependencies("start_id")
    assert len(deps) == 2
    names = {e.name for e in deps}
    assert names == {"alpha", "beta"}


def test_r14_get_dependencies_empty():
    retriever, _ = _make_retriever()
    assert retriever.get_dependencies("leaf_fn") == []


# ===========================================================================
# R15 — get_dependents
# ===========================================================================


def test_r15_get_dependents():
    rows = [_labelled_row(_method_row("dep1", "caller_method"), LABEL_METHOD)]
    retriever, _ = _make_retriever([(REL_CALLS, rows)])
    deps = retriever.get_dependents("target_id")
    assert len(deps) == 1


def test_r15_get_dependents_empty():
    retriever, _ = _make_retriever()
    assert retriever.get_dependents("root_fn") == []


# ===========================================================================
# R16 — get_related_code (depth clamping)
# ===========================================================================


def test_r16_get_related_code_depth_clamped_low():
    """depth=0 should be clamped to 1."""
    retriever, client = _make_retriever([(REL_CALLS, [])])
    retriever.get_related_code("e1", depth=0)
    q = client.read_calls[-1][0]
    assert "*1.." in q


def test_r16_get_related_code_depth_clamped_high():
    """depth=99 should be clamped to 5."""
    retriever, client = _make_retriever([(REL_CALLS, [])])
    retriever.get_related_code("e1", depth=99)
    q = client.read_calls[-1][0]
    assert "*1..5" in q


def test_r16_get_related_code_depth_2():
    retriever, client = _make_retriever([(REL_CALLS, [])])
    retriever.get_related_code("e1", depth=2)
    q = client.read_calls[-1][0]
    assert "*1..2" in q


def test_r16_get_related_code_returns_entities():
    rows = [_labelled_row(_fn_row("r1", "related"), LABEL_FUNCTION)]
    retriever, _ = _make_retriever([(REL_CALLS, rows)])
    related = retriever.get_related_code("start", depth=1)
    assert len(related) == 1
    assert related[0].name == "related"


# ===========================================================================
# R17 — get_entity_context
# ===========================================================================


def test_r17_get_entity_context_returns_dict():
    retriever, _ = _make_retriever()
    ctx = retriever.get_entity_context("some_id")
    assert "entity_id" in ctx
    assert ctx["entity_id"] == "some_id"
    assert "callers" in ctx
    assert "callees" in ctx


def test_r17_get_entity_context_depth_1_includes_class_queries():
    retriever, _ = _make_retriever()
    ctx = retriever.get_entity_context("some_id", depth=1)
    assert "class_methods" in ctx
    assert "class_parents" in ctx
    assert "class_children" in ctx


def test_r17_get_entity_context_with_callers():
    caller_rows = [_labelled_row(_fn_row("c1", "caller"), LABEL_FUNCTION)]
    retriever, _ = _make_retriever([(REL_CALLS, caller_rows)])
    ctx = retriever.get_entity_context("e1")
    # callers and callees both use REL_CALLS fragment; at least one should be populated
    assert isinstance(ctx["callers"], list)
    assert isinstance(ctx["callees"], list)


# ===========================================================================
# R18 — get_code_context for a Method
# ===========================================================================


def test_r18_code_context_for_method():
    """Method entity: should populate entity, file, parent_class, callers, callees."""
    client = StubClient()
    # get_method succeeds (entity resolution order: method first)
    # Use a very specific fragment so it only fires for the get_method query
    client.set_response(f"{LABEL_METHOD} {{id: $id}}", [_method_row("m1", "bark")])
    # defining file — DEFINES appears only in _get_defining_file
    client.set_response(REL_DEFINES, [_file_row("f1")])
    # containing class — CONTAINS appears in _get_containing_class
    client.set_response(f"{LABEL_METHOD} {{id: $method_id}}", [_class_row("c1", "Dog")])
    # callers/callees — both use REL_CALLS; rows are empty so no label access
    client.set_response(REL_CALLS, [])

    retriever = GraphRetriever(client)
    ctx = retriever.get_code_context("m1")

    assert ctx.entity is not None
    assert ctx.entity.label == LABEL_METHOD
    assert ctx.entity.name == "bark"
    assert ctx.file is not None
    assert ctx.file.label == LABEL_FILE
    assert ctx.parent_class is not None
    assert ctx.parent_class.name == "Dog"
    # callers/callees are empty lists (not None)
    assert ctx.callers == []
    assert ctx.callees == []


def test_r18_code_context_method_to_dict():
    client = StubClient()
    client.set_response(f"{LABEL_METHOD} {{id: $id}}", [_method_row("m1", "bark")])
    client.set_response(REL_DEFINES, [_file_row("f1")])
    client.set_response(f"{LABEL_METHOD} {{id: $method_id}}", [_class_row("c1", "Dog")])
    client.set_response(REL_CALLS, [])

    ctx = GraphRetriever(client).get_code_context("m1")
    d = ctx.to_dict()

    assert d["entity"]["id"] == "m1"
    assert d["file"]["id"] == "f1"
    assert d["class"]["id"] == "c1"
    assert isinstance(d["methods"], list)
    assert isinstance(d["callers"], list)
    assert isinstance(d["callees"], list)


# ===========================================================================
# R19 — get_code_context for a Function
# ===========================================================================


def test_r19_code_context_for_function():
    client = StubClient()
    # Method lookup returns nothing (not a method) — match on the specific id query
    client.set_response(f"{LABEL_METHOD} {{id: $id}}", [])
    # Function lookup succeeds
    client.set_response(f"{LABEL_FUNCTION} {{id: $id}}", [_fn_row("fn1", "calculate")])
    client.set_response(REL_DEFINES, [_file_row("f1")])
    client.set_response(REL_CALLS, [])

    ctx = GraphRetriever(client).get_code_context("fn1")

    assert ctx.entity is not None
    assert ctx.entity.label == LABEL_FUNCTION
    assert ctx.parent_class is None   # functions have no parent class
    assert ctx.methods == []          # only classes have methods
    assert ctx.file is not None


# ===========================================================================
# R20 — get_code_context for a Class
# ===========================================================================


def test_r20_code_context_for_class():
    client = StubClient()
    # Neither method nor function — falls through to class
    client.set_response(LABEL_CLASS, [_class_row("c1", "Dog")])
    client.set_response(REL_DEFINES, [_file_row("f1")])
    client.set_response(REL_CONTAINS, [_method_row("m1", "bark")])
    client.set_response(REL_INHERITS, [_class_row("p1", "Animal")])

    ctx = GraphRetriever(client).get_code_context("c1")

    assert ctx.entity is not None
    assert ctx.entity.label == LABEL_CLASS
    assert ctx.file is not None
    # methods and parents populated
    assert len(ctx.methods) >= 1
    assert len(ctx.parents) >= 1


# ===========================================================================
# R21 — get_code_context for unknown entity_id
# ===========================================================================


def test_r21_code_context_unknown_returns_empty():
    retriever, _ = _make_retriever()  # all queries return []
    ctx = retriever.get_code_context("nonexistent_id")

    assert ctx.entity is None
    assert ctx.file is None
    assert ctx.parent_class is None
    assert ctx.methods == []
    assert ctx.parents == []
    assert ctx.children == []
    assert ctx.callers == []
    assert ctx.callees == []


def test_r21_code_context_unknown_to_dict_safe():
    retriever, _ = _make_retriever()
    ctx = retriever.get_code_context("nope")
    d = ctx.to_dict()
    assert d["entity"] is None
    assert d["file"] is None
    assert d["class"] is None


# ===========================================================================
# R22 — find_entity_by_name
# ===========================================================================


def test_r22_find_entity_by_name_found():
    retriever, _ = _make_retriever([
        ("toLower", [_labelled_row(_fn_row("fn1", "calculate"), LABEL_FUNCTION)]),
    ])
    # find_entity_by_name calls find_entities_by_name which uses e.name = $name
    client = StubClient()
    client.set_response("e.name = $name", [
        _labelled_row(_fn_row("fn1", "calculate"), LABEL_FUNCTION)
    ])
    retriever = GraphRetriever(client)
    entity = retriever.find_entity_by_name("calculate")
    assert entity is not None
    assert entity.name == "calculate"


def test_r22_find_entity_by_name_not_found():
    retriever, _ = _make_retriever()
    assert retriever.find_entity_by_name("ghost") is None


# ===========================================================================
# R23 — find_entities_by_name
# ===========================================================================


def test_r23_find_entities_by_name_multiple():
    rows = [
        _labelled_row(_fn_row("fn1", "bark", "/repo/a.py"), LABEL_FUNCTION),
        _labelled_row(_method_row("m1", "bark", "/repo/b.py"), LABEL_METHOD),
    ]
    client = StubClient()
    client.set_response("e.name = $name", rows)
    retriever = GraphRetriever(client)
    entities = retriever.find_entities_by_name("bark")
    assert len(entities) == 2
    assert all(e.name == "bark" for e in entities)


def test_r23_find_entities_by_name_passes_name_param():
    client = StubClient()
    client.set_response("e.name = $name", [])
    retriever = GraphRetriever(client)
    retriever.find_entities_by_name("myFunc")
    params = client.last_params()
    assert params.get("name") == "myFunc"


def test_r23_find_entities_by_name_empty():
    retriever, _ = _make_retriever()
    assert retriever.find_entities_by_name("nope") == []


# ===========================================================================
# R24 — find_entities_in_file alias
# ===========================================================================


def test_r24_find_entities_in_file_is_alias():
    rows = [_labelled_row(_fn_row("fn1", "calc"), LABEL_FUNCTION)]
    retriever, _ = _make_retriever([(REL_DEFINES, rows)])
    result = retriever.find_entities_in_file("file1")
    assert len(result) == 1
    assert result[0].name == "calc"


# ===========================================================================
# R25 — search_code_entities
# ===========================================================================


def test_r25_search_code_entities_returns_matches():
    rows = [
        _labelled_row(_fn_row("fn1", "calculate"), LABEL_FUNCTION),
        _labelled_row(_fn_row("fn2", "calculateTax"), LABEL_FUNCTION),
    ]
    client = StubClient()
    client.set_response("toLower", rows)
    retriever = GraphRetriever(client)
    results = retriever.search_code_entities("calc")
    assert len(results) == 2


def test_r25_search_code_entities_passes_query_param():
    client = StubClient()
    client.set_response("toLower", [])
    retriever = GraphRetriever(client)
    retriever.search_code_entities("calc")
    params = client.last_params()
    assert params.get("query") == "calc"


def test_r25_search_code_entities_empty():
    retriever, _ = _make_retriever()
    assert retriever.search_code_entities("zzz_not_found") == []


def test_r25_search_no_string_interpolation_of_query():
    """The user query must be in parameters, not injected into the Cypher string."""
    client = StubClient()
    client.set_response("toLower", [])
    retriever = GraphRetriever(client)
    retriever.search_code_entities("DROP ALL")
    q, params = client.read_calls[-1]
    # 'DROP ALL' must be in params, never in the query string itself
    assert "DROP ALL" not in q
    assert "DROP ALL" in params.get("query", "")


# ===========================================================================
# R26 — GraphEntity convenience properties
# ===========================================================================


def test_r26_graph_entity_properties():
    e = GraphEntity(
        id="id1",
        label=LABEL_METHOD,
        properties={
            "name": "bark",
            "file_path": "/repo/dog.py",
            "parent_class": "Dog",
            "start_line": 5,
            "end_line": 10,
            "return_type": "void",
            "language": None,
        },
    )
    assert e.name == "bark"
    assert e.file_path == "/repo/dog.py"
    assert e.parent_class == "Dog"
    assert e.start_line == 5
    assert e.end_line == 10
    assert e.return_type == "void"
    assert e.language is None


def test_r26_graph_entity_missing_properties_return_none():
    e = GraphEntity(id="x", label="Function")
    assert e.name is None
    assert e.file_path is None
    assert e.return_type is None
    assert e.parent_class is None


# ===========================================================================
# R27 — CodeContext.to_dict()
# ===========================================================================


def test_r27_code_context_to_dict_full():
    entity = GraphEntity("e1", LABEL_FUNCTION, {"name": "calc", "file_path": "/f.py"})
    file_node = GraphEntity("f1", LABEL_FILE, {"file_path": "/f.py", "language": "python"})
    caller = GraphEntity("c1", LABEL_METHOD, {"name": "run"})
    callee = GraphEntity("d1", LABEL_FUNCTION, {"name": "helper"})

    ctx = CodeContext(
        entity=entity,
        file=file_node,
        callers=[caller],
        callees=[callee],
    )
    d = ctx.to_dict()

    assert d["entity"]["id"] == "e1"
    assert d["entity"]["name"] == "calc"
    assert d["file"]["id"] == "f1"
    assert d["class"] is None
    assert len(d["callers"]) == 1
    assert d["callers"][0]["id"] == "c1"
    assert len(d["callees"]) == 1
    assert d["callees"][0]["id"] == "d1"
    assert d["methods"] == []
    assert d["parents"] == []
    assert d["children"] == []
    assert d["related_entities"] == []


def test_r27_code_context_default_empty():
    ctx = CodeContext()
    d = ctx.to_dict()
    assert d["entity"] is None
    assert d["file"] is None
    assert d["class"] is None
    assert d["methods"] == []
    assert d["callers"] == []


# ===========================================================================
# R28 — GraphRelationship
# ===========================================================================


def test_r28_graph_relationship_fields():
    rel = GraphRelationship(
        source_id="s1",
        target_id="t1",
        rel_type="CALLS",
    )
    assert rel.source_id == "s1"
    assert rel.target_id == "t1"
    assert rel.rel_type == "CALLS"
    assert rel.properties == {}


def test_r28_graph_relationship_with_properties():
    rel = GraphRelationship("a", "b", "INHERITS", {"since": "2024"})
    assert rel.properties["since"] == "2024"


# ===========================================================================
# R29 — retriever never calls execute_query (write safeguard)
# ===========================================================================


def test_r29_no_write_calls_on_get_repository():
    client = StubClient()
    client.set_response(LABEL_REPOSITORY, [_repo_row()])
    GraphRetriever(client).get_repository("r1")
    # If execute_query was called, StubClient would raise; reaching here = pass


def test_r29_no_write_calls_on_get_code_context():
    client = StubClient()
    client.set_response(f"{LABEL_METHOD} {{id: $id}}", [_method_row()])
    client.set_response(REL_DEFINES, [_file_row()])
    client.set_response(f"{LABEL_METHOD} {{id: $method_id}}", [_class_row()])
    client.set_response(REL_CALLS, [])
    GraphRetriever(client).get_code_context("m1")
    # If execute_query was called the test would fail with AssertionError


def test_r29_search_uses_execute_read():
    client = StubClient()
    client.set_response("toLower", [])
    GraphRetriever(client).search_code_entities("foo")
    assert len(client.read_calls) >= 1


# ===========================================================================
# R30 — queries are parameterised (entity IDs never embedded in query string)
# ===========================================================================


def test_r30_get_class_id_is_parameterised():
    client = StubClient()
    client.set_response(LABEL_CLASS, [])
    GraphRetriever(client).get_class("my_class_id_abc123")
    q, params = client.read_calls[-1]
    assert "my_class_id_abc123" not in q
    assert params.get("id") == "my_class_id_abc123"


def test_r30_get_callers_entity_id_is_parameterised():
    client = StubClient()
    client.set_response(REL_CALLS, [])
    GraphRetriever(client).get_callers("sensitive_id_xyz")
    q, params = client.read_calls[-1]
    assert "sensitive_id_xyz" not in q
    assert params.get("entity_id") == "sensitive_id_xyz"


def test_r30_get_file_definitions_file_id_is_parameterised():
    client = StubClient()
    client.set_response(REL_DEFINES, [])
    GraphRetriever(client).get_file_definitions("file_id_123")
    q, params = client.read_calls[-1]
    assert "file_id_123" not in q
    assert params.get("file_id") == "file_id_123"


def test_r30_find_entities_by_name_is_parameterised():
    client = StubClient()
    client.set_response("e.name = $name", [])
    GraphRetriever(client).find_entities_by_name("SensitiveName")
    q, params = client.read_calls[-1]
    assert "SensitiveName" not in q
    assert params.get("name") == "SensitiveName"
