"""
Unit tests for CallResolver.

Each test constructs RepositoryFile / CodeFunction / Call objects directly
(without running the parser/extractor) so that the tests are isolated from
Tree-sitter and test only the resolver logic.

Important extractor behaviour that these tests reflect:
- callee_name is always the *bare* method name — the object prefix is
  stripped by the extractor (``obj.method()`` → ``callee_name="method"``).
- caller_name is the plain function/method name (not the qualified ID).

Covered scenarios
-----------------
Python:
  P1  local function call (same file)
  P2  method calling another method in the same class
  P3  imported function (from utils import calculate)
  P4  cross-file function call (no explicit import in CIM, unique name)
  P5  unresolved function (not defined anywhere)
  P6  ambiguous function (same name in two files, no import)

Java:
  J1  method calling another method in the same class
  J2  inherited method (parent class defined in same or different file)
  J3  cross-file class/method call
  J4  unresolved method
  J5  implemented interface method (interface body not parsed → unresolved)

Integration:
  I1  resolve_repository one-shot helper (Python cross-file)
  I2  original RepositoryFile objects are NOT mutated by resolve_all
  I3  resolve_in_place mutates in place
  I4  calls with no callee_name entry → unresolved

Backward compat:
  B1  Call objects without resolution fields still default correctly
"""

import hashlib
import sys
from dataclasses import replace
from pathlib import Path
from typing import List

HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent.parent
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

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
from analyzer.resolution.resolver import CallResolver, resolve_repository
from analyzer.resolution.symbol_index import SymbolIndex


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _loc():
    return SourceLocation(start_line=0, end_line=1)


def _make_id(file_path: str, qualified: str) -> str:
    return hashlib.sha256(f"{file_path}::{qualified}".encode()).hexdigest()[:16]


def _fn(file_path, name, parent_class=None, calls=None):
    """Construct a CodeFunction with optional calls."""
    if parent_class:
        fid = _make_id(file_path, f"{parent_class}.{name}")
        etype = EntityType.METHOD
    else:
        fid = _make_id(file_path, name)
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
    cid = _make_id(file_path, name)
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
        id="rf_" + hashlib.md5(file_path.encode()).hexdigest()[:6],
        file_path=file_path,
        language=language,
        classes=classes or [],
        functions=functions or [],
        imports=imports or [],
    )


def _call(callee_name, caller_name=None):
    return Call(callee_name=callee_name, caller_name=caller_name, location=_loc())


def _resolved_calls(repo_files: List[RepositoryFile], file_path: str):
    """Run the resolver and return all calls from a given file (flat list)."""
    resolved = resolve_repository(repo_files)
    rf = next(r for r in resolved if r.file_path == file_path)
    calls: List[Call] = []
    for cls in rf.classes:
        for method in cls.methods:
            calls.extend(method.calls)
    for fn in rf.functions:
        calls.extend(fn.calls)
    return calls


# ===========================================================================
# Python scenarios
# ===========================================================================


# P1 — local function call (same file)
# main.py defines both process() and helper(); process() calls helper()

def test_p1_local_function_call_resolved():
    helper_fn = _fn("/repo/main.py", "helper")
    process_fn = _fn(
        "/repo/main.py", "process",
        calls=[_call("helper", caller_name="process")],
    )
    rf = _rf("/repo/main.py", functions=[helper_fn, process_fn])

    calls = _resolved_calls([rf], "/repo/main.py")
    process_call = next(c for c in calls if c.callee_name == "helper")

    assert process_call.resolution_status == ResolutionStatus.RESOLVED
    assert process_call.target_name == "helper"
    assert process_call.target_id == _make_id("/repo/main.py", "helper")


def test_p1_local_function_target_id_matches_entity():
    """target_id must match the actual CodeFunction.id of the callee."""
    helper_fn = _fn("/repo/main.py", "helper")
    process_fn = _fn(
        "/repo/main.py", "process",
        calls=[_call("helper")],
    )
    rf = _rf("/repo/main.py", functions=[helper_fn, process_fn])
    calls = _resolved_calls([rf], "/repo/main.py")
    c = next(x for x in calls if x.callee_name == "helper")
    assert c.target_id == helper_fn.id


# P2 — method calling another method in the same class

def test_p2_same_class_method_call():
    """bark() calls validate() — both on Dog; should resolve to Dog.validate."""
    validate = _fn("/repo/dog.py", "validate", parent_class="Dog")
    bark = _fn(
        "/repo/dog.py", "bark", parent_class="Dog",
        calls=[_call("validate", caller_name="bark")],
    )
    dog_cls = _cls("/repo/dog.py", "Dog", methods=[validate, bark])
    rf = _rf("/repo/dog.py", classes=[dog_cls])

    calls = _resolved_calls([rf], "/repo/dog.py")
    c = next(x for x in calls if x.callee_name == "validate")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_name == "Dog.validate"
    assert c.target_id == validate.id


def test_p2_same_class_multiple_methods():
    """Three methods; each calling one other — all should resolve."""
    m_a = _fn("/repo/svc.py", "a", parent_class="Svc")
    m_b = _fn("/repo/svc.py", "b", parent_class="Svc",
              calls=[_call("a", caller_name="b")])
    m_c = _fn("/repo/svc.py", "c", parent_class="Svc",
              calls=[_call("b", caller_name="c")])
    cls = _cls("/repo/svc.py", "Svc", methods=[m_a, m_b, m_c])
    rf = _rf("/repo/svc.py", classes=[cls])

    calls = _resolved_calls([rf], "/repo/svc.py")
    statuses = {c.callee_name: c.resolution_status for c in calls}
    assert statuses["a"] == ResolutionStatus.RESOLVED
    assert statuses["b"] == ResolutionStatus.RESOLVED


# P3 — imported function (from utils import calculate)

def test_p3_imported_function_resolved():
    calc_fn = _fn("/repo/utils.py", "calculate")
    rf_utils = _rf("/repo/utils.py", functions=[calc_fn])

    imp = Import(module="utils", imported_names=["calculate"])
    process_fn = _fn(
        "/repo/main.py", "process",
        calls=[_call("calculate", caller_name="process")],
    )
    rf_main = _rf("/repo/main.py", functions=[process_fn], imports=[imp])

    calls = _resolved_calls([rf_utils, rf_main], "/repo/main.py")
    c = next(x for x in calls if x.callee_name == "calculate")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_id == calc_fn.id
    assert c.target_name == "calculate"


def test_p3_import_not_present_still_resolves_cross_file():
    """Even without an explicit import in CIM, a unique cross-file name resolves."""
    calc_fn = _fn("/repo/utils.py", "unique_calc_xyz")
    rf_utils = _rf("/repo/utils.py", functions=[calc_fn])

    process_fn = _fn(
        "/repo/main.py", "process",
        calls=[_call("unique_calc_xyz")],
    )
    rf_main = _rf("/repo/main.py", functions=[process_fn])

    calls = _resolved_calls([rf_utils, rf_main], "/repo/main.py")
    c = next(x for x in calls if x.callee_name == "unique_calc_xyz")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_id == calc_fn.id


# P4 — cross-file function call (unique name, no explicit import recorded)

def test_p4_cross_file_unique_name_resolved():
    helper_fn = _fn("/repo/helpers.py", "format_output")
    rf_helpers = _rf("/repo/helpers.py", functions=[helper_fn])

    caller_fn = _fn(
        "/repo/main.py", "run",
        calls=[_call("format_output")],
    )
    rf_main = _rf("/repo/main.py", functions=[caller_fn])

    calls = _resolved_calls([rf_helpers, rf_main], "/repo/main.py")
    c = next(x for x in calls if x.callee_name == "format_output")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_id == helper_fn.id


def test_p4_cross_file_target_name_is_bare():
    """target_name for a module-level function is just the bare name."""
    fn = _fn("/repo/utils.py", "compute")
    rf_utils = _rf("/repo/utils.py", functions=[fn])
    caller = _fn("/repo/main.py", "run", calls=[_call("compute")])
    rf_main = _rf("/repo/main.py", functions=[caller])

    calls = _resolved_calls([rf_utils, rf_main], "/repo/main.py")
    c = next(x for x in calls if x.callee_name == "compute")

    assert c.target_name == "compute"


# P5 — unresolved function (not defined anywhere)

def test_p5_unresolved_function():
    caller_fn = _fn(
        "/repo/main.py", "process",
        calls=[_call("totally_unknown_fn")],
    )
    rf = _rf("/repo/main.py", functions=[caller_fn])

    calls = _resolved_calls([rf], "/repo/main.py")
    c = next(x for x in calls if x.callee_name == "totally_unknown_fn")

    assert c.resolution_status == ResolutionStatus.UNRESOLVED
    assert c.target_id is None
    assert c.target_name is None


def test_p5_unresolved_has_no_target():
    caller_fn = _fn("/repo/x.py", "f", calls=[_call("ghost")])
    rf = _rf("/repo/x.py", functions=[caller_fn])
    calls = _resolved_calls([rf], "/repo/x.py")
    c = next(x for x in calls if x.callee_name == "ghost")
    assert c.target_id is None
    assert c.target_name is None


# P6 — ambiguous function (same name in two files, no import)

def test_p6_ambiguous_function():
    fn_a = _fn("/repo/a.py", "helper")
    fn_b = _fn("/repo/b.py", "helper")
    rf_a = _rf("/repo/a.py", functions=[fn_a])
    rf_b = _rf("/repo/b.py", functions=[fn_b])

    caller_fn = _fn(
        "/repo/main.py", "run",
        calls=[_call("helper")],
    )
    rf_main = _rf("/repo/main.py", functions=[caller_fn])

    calls = _resolved_calls([rf_a, rf_b, rf_main], "/repo/main.py")
    c = next(x for x in calls if x.callee_name == "helper")

    assert c.resolution_status == ResolutionStatus.AMBIGUOUS
    assert c.target_id is None


def test_p6_ambiguous_does_not_pick_one():
    """Resolver must NOT guess when ambiguous."""
    fn1 = _fn("/repo/x.py", "do_work")
    fn2 = _fn("/repo/y.py", "do_work")
    caller = _fn("/repo/main.py", "run", calls=[_call("do_work")])
    calls = _resolved_calls(
        [_rf("/repo/x.py", functions=[fn1]),
         _rf("/repo/y.py", functions=[fn2]),
         _rf("/repo/main.py", functions=[caller])],
        "/repo/main.py",
    )
    c = next(x for x in calls if x.callee_name == "do_work")
    assert c.target_id is None


# ===========================================================================
# Java scenarios
# ===========================================================================


# J1 — method calling another method in the same class

def test_j1_same_class_method_java():
    log_m = _fn("/repo/Service.java", "log", parent_class="Service")
    process_m = _fn(
        "/repo/Service.java", "process", parent_class="Service",
        calls=[_call("log", caller_name="process")],
    )
    svc_cls = _cls("/repo/Service.java", "Service", methods=[log_m, process_m])
    rf = _rf("/repo/Service.java", language="java", classes=[svc_cls])

    calls = _resolved_calls([rf], "/repo/Service.java")
    c = next(x for x in calls if x.callee_name == "log")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_name == "Service.log"
    assert c.target_id == log_m.id


# J2 — inherited method (parent class defines the method)

def test_j2_inherited_method():
    """Dog.run() calls speak() which is defined on Animal, not Dog."""
    speak_m = _fn("/repo/Animal.java", "speak", parent_class="Animal")
    animal_cls = _cls("/repo/Animal.java", "Animal", methods=[speak_m])
    rf_animal = _rf("/repo/Animal.java", language="java", classes=[animal_cls])

    run_m = _fn(
        "/repo/Dog.java", "run", parent_class="Dog",
        calls=[_call("speak", caller_name="run")],
    )
    dog_cls = _cls("/repo/Dog.java", "Dog", parents=["Animal"], methods=[run_m])
    rf_dog = _rf("/repo/Dog.java", language="java", classes=[dog_cls])

    calls = _resolved_calls([rf_animal, rf_dog], "/repo/Dog.java")
    c = next(x for x in calls if x.callee_name == "speak")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_name == "Animal.speak"
    assert c.target_id == speak_m.id


def test_j2_inherited_method_same_file():
    """Animal and Dog in the same Java file — inherited method still resolves."""
    speak_m = _fn("/repo/Animals.java", "speak", parent_class="Animal")
    animal_cls = _cls("/repo/Animals.java", "Animal", methods=[speak_m])
    run_m = _fn(
        "/repo/Animals.java", "run", parent_class="Dog",
        calls=[_call("speak", caller_name="run")],
    )
    dog_cls = _cls("/repo/Animals.java", "Dog", parents=["Animal"], methods=[run_m])
    rf = _rf("/repo/Animals.java", language="java", classes=[animal_cls, dog_cls])

    calls = _resolved_calls([rf], "/repo/Animals.java")
    c = next(x for x in calls if x.callee_name == "speak")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_name == "Animal.speak"


# J3 — cross-file class/method call (unique method name, different files)

def test_j3_cross_file_method_call_java():
    calc_m = _fn("/repo/Calculator.java", "add", parent_class="Calculator")
    calc_cls = _cls("/repo/Calculator.java", "Calculator", methods=[calc_m])
    rf_calc = _rf("/repo/Calculator.java", language="java", classes=[calc_cls])

    # The extractor strips the object: calc.add(x,y) → callee_name="add"
    use_m = _fn(
        "/repo/Main.java", "run", parent_class="Main",
        calls=[_call("add", caller_name="run")],
    )
    main_cls = _cls("/repo/Main.java", "Main", methods=[use_m])
    rf_main = _rf("/repo/Main.java", language="java", classes=[main_cls])

    calls = _resolved_calls([rf_calc, rf_main], "/repo/Main.java")
    c = next(x for x in calls if x.callee_name == "add")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_name == "Calculator.add"
    assert c.target_id == calc_m.id


# J4 — unresolved method (not defined in any indexed file)

def test_j4_unresolved_java_method():
    use_m = _fn(
        "/repo/Main.java", "run", parent_class="Main",
        calls=[_call("phantomMethod", caller_name="run")],
    )
    main_cls = _cls("/repo/Main.java", "Main", methods=[use_m])
    rf = _rf("/repo/Main.java", language="java", classes=[main_cls])

    calls = _resolved_calls([rf], "/repo/Main.java")
    c = next(x for x in calls if x.callee_name == "phantomMethod")

    assert c.resolution_status == ResolutionStatus.UNRESOLVED
    assert c.target_id is None


# J5 — interface method: Dog implements Runnable but we never indexed Runnable's
#       body (it's a JDK type), so the call to Runnable's methods is unresolved

def test_j5_interface_method_unresolved():
    """A call to a built-in interface method that is not in the index."""
    run_m = _fn(
        "/repo/Dog.java", "start", parent_class="Dog",
        calls=[_call("run", caller_name="start")],  # java.lang.Runnable.run
    )
    dog_cls = _cls("/repo/Dog.java", "Dog", parents=["Runnable"], methods=[run_m])
    rf = _rf("/repo/Dog.java", language="java", classes=[dog_cls])

    calls = _resolved_calls([rf], "/repo/Dog.java")
    c = next(x for x in calls if x.callee_name == "run")
    # "run" is not defined anywhere in the index → unresolved
    assert c.resolution_status == ResolutionStatus.UNRESOLVED


# J5b — Dog.run() calling Dog.bark() — both in same class — should resolve

def test_j5b_implemented_interface_method_calls_own_method():
    """Dog implements Runnable; run() calls bark() which IS defined on Dog."""
    bark_m = _fn("/repo/Dog.java", "bark", parent_class="Dog")
    run_m = _fn(
        "/repo/Dog.java", "run", parent_class="Dog",
        calls=[_call("bark", caller_name="run")],
    )
    dog_cls = _cls("/repo/Dog.java", "Dog", parents=["Animal", "Runnable"],
                   methods=[bark_m, run_m])
    rf = _rf("/repo/Dog.java", language="java", classes=[dog_cls])

    calls = _resolved_calls([rf], "/repo/Dog.java")
    c = next(x for x in calls if x.callee_name == "bark")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_name == "Dog.bark"


# ===========================================================================
# Integration tests
# ===========================================================================


def test_i1_resolve_repository_cross_file_python():
    """resolve_repository() one-shot helper: process() → calculate() cross-file."""
    calc_fn = _fn("/repo/utils.py", "calculate")
    rf_utils = _rf("/repo/utils.py", functions=[calc_fn])

    imp = Import(module="utils", imported_names=["calculate"])
    process_fn = _fn(
        "/repo/main.py", "process",
        calls=[_call("calculate")],
    )
    rf_main = _rf("/repo/main.py", functions=[process_fn], imports=[imp])

    resolved = resolve_repository([rf_utils, rf_main])

    rf_main_r = next(r for r in resolved if r.file_path == "/repo/main.py")
    c = next(x for x in rf_main_r.functions[0].calls if x.callee_name == "calculate")

    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_id == calc_fn.id


def test_i2_original_not_mutated():
    """resolve_all() must not mutate the original RepositoryFile objects."""
    caller_fn = _fn("/repo/main.py", "run", calls=[_call("helper")])
    helper_fn = _fn("/repo/main.py", "helper")
    rf = _rf("/repo/main.py", functions=[caller_fn, helper_fn])

    original_status = rf.functions[0].calls[0].resolution_status

    index = SymbolIndex.build([rf])
    resolver = CallResolver(index)
    resolver.resolve_all([rf])  # result discarded

    # Original call must still have default status
    assert rf.functions[0].calls[0].resolution_status == original_status
    assert rf.functions[0].calls[0].target_id is None


def test_i3_resolve_in_place_mutates():
    """resolve_in_place() must update calls on the original objects."""
    helper_fn = _fn("/repo/main.py", "helper")
    caller_fn = _fn("/repo/main.py", "run", calls=[_call("helper")])
    rf = _rf("/repo/main.py", functions=[helper_fn, caller_fn])

    index = SymbolIndex.build([rf])
    resolver = CallResolver(index)
    resolver.resolve_in_place([rf])

    c = rf.functions[1].calls[0]
    assert c.resolution_status == ResolutionStatus.RESOLVED
    assert c.target_id == helper_fn.id


def test_i4_empty_repo_files():
    """resolve_repository on empty list returns empty list."""
    result = resolve_repository([])
    assert result == []


def test_i5_file_with_no_calls():
    """A file with functions that have no calls returns intact."""
    fn = _fn("/repo/utils.py", "pure")
    rf = _rf("/repo/utils.py", functions=[fn])
    resolved = resolve_repository([rf])
    assert len(resolved) == 1
    assert resolved[0].functions[0].calls == []


def test_i6_multiple_calls_in_one_function():
    """A function with several calls — each should be resolved independently."""
    fn_a = _fn("/repo/utils.py", "alpha")
    fn_b = _fn("/repo/utils.py", "beta")
    caller = _fn(
        "/repo/utils.py", "main_fn",
        calls=[_call("alpha"), _call("beta"), _call("gamma")],
    )
    rf = _rf("/repo/utils.py", functions=[fn_a, fn_b, caller])
    calls = _resolved_calls([rf], "/repo/utils.py")
    by_name = {c.callee_name: c for c in calls}

    assert by_name["alpha"].resolution_status == ResolutionStatus.RESOLVED
    assert by_name["beta"].resolution_status == ResolutionStatus.RESOLVED
    assert by_name["gamma"].resolution_status == ResolutionStatus.UNRESOLVED


# ===========================================================================
# Backward-compatibility tests
# ===========================================================================


def test_b1_call_default_resolution_status():
    """A freshly created Call must default to UNRESOLVED."""
    c = Call(callee_name="foo")
    assert c.resolution_status == ResolutionStatus.UNRESOLVED
    assert c.target_id is None
    assert c.target_name is None


def test_b1_call_existing_fields_unchanged():
    """Existing Call fields (callee_name, caller_name, location) still work."""
    loc = SourceLocation(start_line=3, end_line=3)
    c = Call(callee_name="bar", caller_name="baz", location=loc)
    assert c.callee_name == "bar"
    assert c.caller_name == "baz"
    assert c.location.start_line == 3


def test_b1_resolution_status_values():
    """ResolutionStatus string values match the spec."""
    assert ResolutionStatus.RESOLVED == "resolved"
    assert ResolutionStatus.UNRESOLVED == "unresolved"
    assert ResolutionStatus.AMBIGUOUS == "ambiguous"


def test_b1_call_dataclass_is_immutable_via_replace():
    """dataclasses.replace works on the extended Call."""
    c = Call(callee_name="foo")
    c2 = replace(c, resolution_status=ResolutionStatus.RESOLVED, target_id="abc")
    assert c2.resolution_status == ResolutionStatus.RESOLVED
    assert c2.target_id == "abc"
    # Original unchanged
    assert c.resolution_status == ResolutionStatus.UNRESOLVED


# ===========================================================================
# Fixture-file integration tests (uses real Tree-sitter parsing)
# ===========================================================================


def test_fixture_python_sample_calls_resolved():
    """
    Run the real Python extractor on the sample fixture, then resolve.

    sample.py:
      - Dog.bark() calls format_sound()  → unresolved (not defined in file)
      - standalone() calls add()         → unresolved (not defined in file)
    """
    from analyzer.extraction.python_extractor import extract_python
    from analyzer.parsers.python.parser import parse_python

    fixture = (
        LEGACYLENS_ROOT / "tests" / "fixtures" / "ast_samples" / "sample.py"
    )
    src = fixture.read_bytes()
    pr = parse_python(src)
    rf = extract_python(pr, file_path=str(fixture), file_id="sample_py")

    resolved_files = resolve_repository([rf])
    rf_r = resolved_files[0]

    # standalone() calls add() — add is not defined → unresolved
    standalone = next(f for f in rf_r.functions if f.name == "standalone")
    add_call = next(c for c in standalone.calls if c.callee_name == "add")
    assert add_call.resolution_status == ResolutionStatus.UNRESOLVED

    # Dog.bark() calls format_sound() — also not defined → unresolved
    dog = next(c for c in rf_r.classes if c.name == "Dog")
    bark = next(m for m in dog.methods if m.name == "bark")
    fs_call = next(c for c in bark.calls if c.callee_name == "format_sound")
    assert fs_call.resolution_status == ResolutionStatus.UNRESOLVED


def test_fixture_java_sample_calls_resolved():
    """
    Run the real Java extractor on the Sample fixture, then resolve.

    Sample.java:
      - Dog.bark() calls formatSound()   → not defined in file → unresolved
      - Dog.run()  calls bark()          → Dog.bark IS defined → resolved
    """
    from analyzer.extraction.java_extractor import extract_java
    from analyzer.parsers.java.parser import parse_java

    fixture = (
        LEGACYLENS_ROOT / "tests" / "fixtures" / "ast_samples" / "Sample.java"
    )
    src = fixture.read_bytes()
    pr = parse_java(src)
    rf = extract_java(pr, file_path=str(fixture), file_id="sample_java")

    resolved_files = resolve_repository([rf])
    rf_r = resolved_files[0]

    dog = next(c for c in rf_r.classes if c.name == "Dog")

    # Dog.bark() calls formatSound → unresolved
    bark = next(m for m in dog.methods if m.name == "bark")
    fs_call = next(c for c in bark.calls if c.callee_name == "formatSound")
    assert fs_call.resolution_status == ResolutionStatus.UNRESOLVED

    # Dog.run() calls bark() → Dog.bark IS indexed → resolved
    run = next(m for m in dog.methods if m.name == "run")
    bark_call = next(c for c in run.calls if c.callee_name == "bark")
    assert bark_call.resolution_status == ResolutionStatus.RESOLVED
    assert bark_call.target_name == "Dog.bark"


def test_fixture_cross_file_python_resolution():
    """
    Two files: main.py imports and calls calculate() from utils.py.
    Resolver must cross the file boundary and resolve to utils.calculate.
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
    rf_utils = extract_python(pr_utils, file_path="/repo/utils.py", file_id="utils")

    pr_main = parse_python(main_src)
    rf_main = extract_python(pr_main, file_path="/repo/main.py", file_id="main")

    resolved = resolve_repository([rf_utils, rf_main])
    rf_main_r = next(r for r in resolved if r.file_path == "/repo/main.py")

    process_fn = next(f for f in rf_main_r.functions if f.name == "process")
    calc_call = next(c for c in process_fn.calls if c.callee_name == "calculate")

    assert calc_call.resolution_status == ResolutionStatus.RESOLVED
    calc_id = hashlib.sha256("/repo/utils.py::calculate".encode()).hexdigest()[:16]
    assert calc_call.target_id == calc_id


def test_fixture_cross_file_java_resolution():
    """
    Two Java files: Main.java calls formatSound() which is only in Formatter.java.
    Resolver must cross the file boundary.
    """
    from analyzer.extraction.java_extractor import extract_java
    from analyzer.parsers.java.parser import parse_java

    formatter_src = b"""
public class Formatter {
    public String formatSound(String s, int v) {
        return s.repeat(v);
    }
}
"""
    main_src = b"""
public class Main {
    public void run() {
        String r = formatSound("woof", 3);
    }
}
"""
    pr_fmt = parse_java(formatter_src)
    rf_fmt = extract_java(pr_fmt, file_path="/repo/Formatter.java", file_id="fmt")

    pr_main = parse_java(main_src)
    rf_main = extract_java(pr_main, file_path="/repo/Main.java", file_id="main")

    resolved = resolve_repository([rf_fmt, rf_main])
    rf_main_r = next(r for r in resolved if r.file_path == "/repo/Main.java")

    main_cls = next(c for c in rf_main_r.classes if c.name == "Main")
    run_m = next(m for m in main_cls.methods if m.name == "run")
    fs_call = next(c for c in run_m.calls if c.callee_name == "formatSound")

    assert fs_call.resolution_status == ResolutionStatus.RESOLVED
    fmt_id = hashlib.sha256(
        "/repo/Formatter.java::Formatter.formatSound".encode()
    ).hexdigest()[:16]
    assert fs_call.target_id == fmt_id
