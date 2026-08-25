"""
Unit tests for Step 3: Tree-sitter parsing and Code Intelligence Model extraction.

Covers:
- Python parser: empty file, invalid syntax, valid source
- Java parser: empty file, invalid syntax, valid source
- Python extractor: imports, classes, inheritance, functions, methods,
  parameters, calls, source locations
- Java extractor: imports, classes, inheritance, methods, parameters, calls
- Edge cases: nested functions, multiple classes, empty files
"""

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

from analyzer.extraction.java_extractor import extract_java
from analyzer.extraction.python_extractor import extract_python
from analyzer.models.code_intelligence import EntityType
from analyzer.parsers.java.parser import parse_java
from analyzer.parsers.python.parser import parse_python

# ---------------------------------------------------------------------------
# Fixture paths
# ---------------------------------------------------------------------------

FIXTURE_DIR = LEGACYLENS_ROOT / "tests" / "fixtures" / "ast_samples"
PY_FIXTURE = FIXTURE_DIR / "sample.py"
JAVA_FIXTURE = FIXTURE_DIR / "Sample.java"

# ===========================================================================
# Python parser
# ===========================================================================


def test_parse_python_empty():
    result = parse_python(b"")
    assert result.root_node is not None
    assert result.error_message is None


def test_parse_python_valid():
    result = parse_python(b"x = 1\n")
    assert result.root_node is not None
    assert result.language == "python"
    assert not result.has_errors


def test_parse_python_invalid_syntax():
    result = parse_python(b"def (:\n")
    assert result.root_node is not None
    assert result.has_errors is True


def test_parse_python_wrong_type():
    result = parse_python("not bytes")  # type: ignore[arg-type]
    assert result.error_message is not None


# ===========================================================================
# Java parser
# ===========================================================================


def test_parse_java_empty():
    result = parse_java(b"")
    assert result.root_node is not None
    assert result.error_message is None


def test_parse_java_valid():
    result = parse_java(b"public class A {}\n")
    assert result.root_node is not None
    assert result.language == "java"
    assert not result.has_errors


def test_parse_java_invalid_syntax():
    result = parse_java(b"class { broken ;;;\n")
    assert result.root_node is not None
    assert result.has_errors is True


def test_parse_java_wrong_type():
    result = parse_java("not bytes")  # type: ignore[arg-type]
    assert result.error_message is not None


# ===========================================================================
# Python extractor — imports
# ===========================================================================

PY_IMPORTS = b"import os\nfrom pathlib import Path, PurePath\n"


def _py_extract(src: bytes, file_path: str = "/repo/test.py"):
    result = parse_python(src)
    return extract_python(result, file_path=file_path, file_id="abc123")


def test_python_import_simple():
    rf = _py_extract(PY_IMPORTS)
    modules = [i.module for i in rf.imports]
    assert "os" in modules


def test_python_import_from():
    rf = _py_extract(PY_IMPORTS)
    from_imports = [i for i in rf.imports if i.module == "pathlib"]
    assert len(from_imports) == 1
    assert "Path" in from_imports[0].imported_names
    assert "PurePath" in from_imports[0].imported_names


# ===========================================================================
# Python extractor — classes and inheritance
# ===========================================================================

PY_CLASS = b"""
class Animal:
    pass

class Dog(Animal):
    pass
"""


def test_python_class_count():
    rf = _py_extract(PY_CLASS)
    assert len(rf.classes) == 2


def test_python_class_names():
    rf = _py_extract(PY_CLASS)
    names = [c.name for c in rf.classes]
    assert "Animal" in names
    assert "Dog" in names


def test_python_inheritance():
    rf = _py_extract(PY_CLASS)
    dog = next(c for c in rf.classes if c.name == "Dog")
    assert "Animal" in dog.parent_classes


def test_python_no_parent_for_base_class():
    rf = _py_extract(PY_CLASS)
    animal = next(c for c in rf.classes if c.name == "Animal")
    assert animal.parent_classes == []


# ===========================================================================
# Python extractor — functions and methods
# ===========================================================================

PY_FUNC = b"""
class MyClass:
    def method_a(self, x: int) -> str:
        return str(x)

    def method_b(self):
        pass

def top_level(a, b):
    return a + b
"""


def test_python_methods_extracted():
    rf = _py_extract(PY_FUNC)
    cls = rf.classes[0]
    method_names = [m.name for m in cls.methods]
    assert "method_a" in method_names
    assert "method_b" in method_names


def test_python_method_entity_type():
    rf = _py_extract(PY_FUNC)
    for method in rf.classes[0].methods:
        assert method.entity_type == EntityType.METHOD


def test_python_method_parent_class():
    rf = _py_extract(PY_FUNC)
    for method in rf.classes[0].methods:
        assert method.parent_class == "MyClass"


def test_python_module_level_function():
    rf = _py_extract(PY_FUNC)
    fn_names = [f.name for f in rf.functions]
    assert "top_level" in fn_names


def test_python_function_entity_type():
    rf = _py_extract(PY_FUNC)
    for fn in rf.functions:
        assert fn.entity_type == EntityType.FUNCTION


# ===========================================================================
# Python extractor — parameters
# ===========================================================================

PY_PARAMS = b"""
def greet(name: str, greeting: str = "Hello") -> str:
    return greeting + name
"""


def test_python_parameter_names():
    rf = _py_extract(PY_PARAMS)
    fn = rf.functions[0]
    param_names = [p.name for p in fn.parameters]
    assert "name" in param_names
    assert "greeting" in param_names


def test_python_parameter_type_annotation():
    rf = _py_extract(PY_PARAMS)
    fn = rf.functions[0]
    name_param = next(p for p in fn.parameters if p.name == "name")
    assert name_param.type_annotation == "str"


def test_python_parameter_default_value():
    rf = _py_extract(PY_PARAMS)
    fn = rf.functions[0]
    greeting_param = next(p for p in fn.parameters if p.name == "greeting")
    assert greeting_param.default_value is not None


def test_python_return_type():
    rf = _py_extract(PY_PARAMS)
    fn = rf.functions[0]
    assert fn.return_type == "str"


# ===========================================================================
# Python extractor — calls
# ===========================================================================

PY_CALLS = b"""
def process():
    result = compute(1, 2)
    log(result)
    return result
"""


def test_python_calls_extracted():
    rf = _py_extract(PY_CALLS)
    fn = rf.functions[0]
    callee_names = [c.callee_name for c in fn.calls]
    assert "compute" in callee_names
    assert "log" in callee_names


def test_python_call_caller_name():
    rf = _py_extract(PY_CALLS)
    fn = rf.functions[0]
    for call in fn.calls:
        assert call.caller_name == "process"


# ===========================================================================
# Python extractor — source locations
# ===========================================================================

PY_LOC = b"class Foo:\n    def bar(self):\n        pass\n"


def test_python_class_location():
    rf = _py_extract(PY_LOC)
    cls = rf.classes[0]
    assert cls.location.start_line == 0
    assert cls.location.end_line >= 2


def test_python_method_location():
    rf = _py_extract(PY_LOC)
    method = rf.classes[0].methods[0]
    assert method.location.start_line == 1


# ===========================================================================
# Python extractor — edge cases
# ===========================================================================


def test_python_empty_source():
    rf = _py_extract(b"")
    assert rf.classes == []
    assert rf.functions == []
    assert rf.imports == []


def test_python_multiple_classes():
    src = b"class A:\n    pass\nclass B:\n    pass\nclass C:\n    pass\n"
    rf = _py_extract(src)
    assert len(rf.classes) == 3


def test_python_nested_function():
    src = b"""
def outer():
    def inner():
        pass
    return inner
"""
    rf = _py_extract(src)
    # outer is a top-level function; inner is nested inside — not extracted as module-level
    fn_names = [f.name for f in rf.functions]
    assert "outer" in fn_names
    assert "inner" not in fn_names


def test_python_fixture_file():
    """Smoke test against the real fixture file."""
    src = PY_FIXTURE.read_bytes()
    result = parse_python(src)
    rf = extract_python(result, file_path=str(PY_FIXTURE), file_id="fixture")
    assert len(rf.classes) == 2
    class_names = [c.name for c in rf.classes]
    assert "Animal" in class_names
    assert "Dog" in class_names
    dog = next(c for c in rf.classes if c.name == "Dog")
    assert "Animal" in dog.parent_classes
    assert len(rf.functions) == 1
    assert rf.functions[0].name == "standalone"


# ===========================================================================
# Java extractor — imports
# ===========================================================================

JAVA_IMPORTS = b"import java.util.List;\nimport java.io.File;\n"


def _java_extract(src: bytes, file_path: str = "/repo/Test.java"):
    result = parse_java(src)
    return extract_java(result, file_path=file_path, file_id="abc123")


def test_java_import_module():
    rf = _java_extract(JAVA_IMPORTS)
    modules = [i.module for i in rf.imports]
    assert "java.util" in modules
    assert "java.io" in modules


def test_java_import_name():
    rf = _java_extract(JAVA_IMPORTS)
    list_imp = next(i for i in rf.imports if i.module == "java.util")
    assert "List" in list_imp.imported_names


# ===========================================================================
# Java extractor — classes and inheritance
# ===========================================================================

JAVA_CLASS = b"""
public class Animal {}
class Dog extends Animal implements Runnable {}
"""


def test_java_class_count():
    rf = _java_extract(JAVA_CLASS)
    assert len(rf.classes) == 2


def test_java_class_names():
    rf = _java_extract(JAVA_CLASS)
    names = [c.name for c in rf.classes]
    assert "Animal" in names
    assert "Dog" in names


def test_java_inheritance_extends():
    rf = _java_extract(JAVA_CLASS)
    dog = next(c for c in rf.classes if c.name == "Dog")
    assert "Animal" in dog.parent_classes


def test_java_inheritance_implements():
    rf = _java_extract(JAVA_CLASS)
    dog = next(c for c in rf.classes if c.name == "Dog")
    assert "Runnable" in dog.parent_classes


# ===========================================================================
# Java extractor — methods and parameters
# ===========================================================================

JAVA_METHOD = b"""
public class Calculator {
    public int add(int a, int b) {
        return a + b;
    }
    public void reset() {}
}
"""


def test_java_method_names():
    rf = _java_extract(JAVA_METHOD)
    cls = rf.classes[0]
    names = [m.name for m in cls.methods]
    assert "add" in names
    assert "reset" in names


def test_java_method_entity_type():
    rf = _java_extract(JAVA_METHOD)
    for method in rf.classes[0].methods:
        assert method.entity_type == EntityType.METHOD


def test_java_method_parent_class():
    rf = _java_extract(JAVA_METHOD)
    for method in rf.classes[0].methods:
        assert method.parent_class == "Calculator"


def test_java_parameter_names():
    rf = _java_extract(JAVA_METHOD)
    cls = rf.classes[0]
    add = next(m for m in cls.methods if m.name == "add")
    param_names = [p.name for p in add.parameters]
    assert "a" in param_names
    assert "b" in param_names


def test_java_parameter_type():
    rf = _java_extract(JAVA_METHOD)
    cls = rf.classes[0]
    add = next(m for m in cls.methods if m.name == "add")
    a_param = next(p for p in add.parameters if p.name == "a")
    assert a_param.type_annotation == "int"


def test_java_return_type():
    rf = _java_extract(JAVA_METHOD)
    cls = rf.classes[0]
    add = next(m for m in cls.methods if m.name == "add")
    assert add.return_type == "int"


# ===========================================================================
# Java extractor — calls
# ===========================================================================

JAVA_CALLS = b"""
public class Service {
    public void process() {
        String result = compute(1, 2);
        log(result);
    }
}
"""


def test_java_calls_extracted():
    rf = _java_extract(JAVA_CALLS)
    method = rf.classes[0].methods[0]
    callee_names = [c.callee_name for c in method.calls]
    assert "compute" in callee_names
    assert "log" in callee_names


def test_java_call_caller_name():
    rf = _java_extract(JAVA_CALLS)
    method = rf.classes[0].methods[0]
    for call in method.calls:
        assert call.caller_name == "process"


# ===========================================================================
# Java extractor — source locations
# ===========================================================================

JAVA_LOC = b"public class Foo {\n    public void bar() {}\n}\n"


def test_java_class_location():
    rf = _java_extract(JAVA_LOC)
    cls = rf.classes[0]
    assert cls.location.start_line == 0


def test_java_method_location():
    rf = _java_extract(JAVA_LOC)
    method = rf.classes[0].methods[0]
    assert method.location.start_line == 1


# ===========================================================================
# Java extractor — edge cases
# ===========================================================================


def test_java_empty_source():
    rf = _java_extract(b"")
    assert rf.classes == []
    assert rf.imports == []


def test_java_multiple_classes():
    src = b"class A {}\nclass B {}\nclass C {}\n"
    rf = _java_extract(src)
    assert len(rf.classes) == 3


def test_java_fixture_file():
    """Smoke test against the real fixture file."""
    src = JAVA_FIXTURE.read_bytes()
    result = parse_java(src)
    rf = extract_java(result, file_path=str(JAVA_FIXTURE), file_id="fixture")
    assert len(rf.classes) == 2
    class_names = [c.name for c in rf.classes]
    assert "Animal" in class_names
    assert "Dog" in class_names
    dog = next(c for c in rf.classes if c.name == "Dog")
    assert "Animal" in dog.parent_classes
    assert "Runnable" in dog.parent_classes
    assert len(rf.imports) == 2
