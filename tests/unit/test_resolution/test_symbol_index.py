"""
Unit tests for SymbolIndex.

Covers indexing of classes, methods, functions, imports, and all lookup
variants (bare name, ClassName.method, module.name, module.ClassName.method).
"""

import hashlib
import sys
from pathlib import Path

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
    SourceLocation,
)
from analyzer.resolution.symbol_index import SymbolIndex, _module_stem


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _loc():
    return SourceLocation(start_line=0, end_line=1)


def _make_id(file_path: str, qualified: str) -> str:
    return hashlib.sha256(f"{file_path}::{qualified}".encode()).hexdigest()[:16]


def _make_function(file_path, name, parent_class=None):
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
    )


def _make_class(file_path, name, parents=None, methods=None):
    cid = _make_id(file_path, name)
    return CodeClass(
        id=cid,
        name=name,
        file_path=file_path,
        location=_loc(),
        parent_classes=parents or [],
        methods=methods or [],
    )


def _make_rf(file_path, classes=None, functions=None, imports=None):
    return RepositoryFile(
        id="rf_" + file_path[-4:],
        file_path=file_path,
        language="python",
        classes=classes or [],
        functions=functions or [],
        imports=imports or [],
    )


# ---------------------------------------------------------------------------
# module_stem helper
# ---------------------------------------------------------------------------


def test_module_stem_python():
    assert _module_stem("/repo/utils.py") == "utils"


def test_module_stem_java():
    assert _module_stem("/repo/Calculator.java") == "Calculator"


def test_module_stem_nested():
    assert _module_stem("/repo/src/helpers.py") == "helpers"


def test_module_stem_empty():
    assert _module_stem("") == ""


# ---------------------------------------------------------------------------
# Basic indexing
# ---------------------------------------------------------------------------


def test_index_module_level_function():
    fn = _make_function("/repo/utils.py", "calculate")
    rf = _make_rf("/repo/utils.py", functions=[fn])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup("calculate")
    assert len(hits) == 1
    assert hits[0].name == "calculate"
    assert hits[0].entity_type == EntityType.FUNCTION


def test_index_method():
    method = _make_function("/repo/dog.py", "bark", parent_class="Dog")
    cls = _make_class("/repo/dog.py", "Dog", methods=[method])
    rf = _make_rf("/repo/dog.py", classes=[cls])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup("bark")
    assert len(hits) == 1
    assert hits[0].entity_type == EntityType.METHOD
    assert hits[0].parent_class == "Dog"


def test_index_class():
    cls = _make_class("/repo/dog.py", "Dog")
    rf = _make_rf("/repo/dog.py", classes=[cls])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup("Dog")
    assert any(e.entity_type == EntityType.CLASS for e in hits)


def test_index_qualified_method_key():
    method = _make_function("/repo/dog.py", "bark", parent_class="Dog")
    cls = _make_class("/repo/dog.py", "Dog", methods=[method])
    rf = _make_rf("/repo/dog.py", classes=[cls])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup("Dog.bark")
    assert len(hits) == 1
    assert hits[0].qualified_name == "Dog.bark"


def test_index_module_dotname_key():
    fn = _make_function("/repo/utils.py", "calculate")
    rf = _make_rf("/repo/utils.py", functions=[fn])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup("utils.calculate")
    assert len(hits) == 1


def test_index_module_qualified_method_key():
    method = _make_function("/repo/dog.py", "bark", parent_class="Dog")
    cls = _make_class("/repo/dog.py", "Dog", methods=[method])
    rf = _make_rf("/repo/dog.py", classes=[cls])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup("dog.Dog.bark")
    assert len(hits) == 1


def test_index_multiple_files():
    fn1 = _make_function("/repo/a.py", "helper")
    fn2 = _make_function("/repo/b.py", "helper")
    rf1 = _make_rf("/repo/a.py", functions=[fn1])
    rf2 = _make_rf("/repo/b.py", functions=[fn2])
    idx = SymbolIndex.build([rf1, rf2])

    hits = idx.lookup("helper")
    assert len(hits) == 2


# ---------------------------------------------------------------------------
# lookup_in_file
# ---------------------------------------------------------------------------


def test_lookup_in_file_finds_local():
    fn = _make_function("/repo/utils.py", "calculate")
    rf = _make_rf("/repo/utils.py", functions=[fn])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup_in_file("calculate", "/repo/utils.py")
    assert len(hits) == 1


def test_lookup_in_file_excludes_other_files():
    fn = _make_function("/repo/utils.py", "calculate")
    rf = _make_rf("/repo/utils.py", functions=[fn])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup_in_file("calculate", "/repo/other.py")
    assert hits == []


# ---------------------------------------------------------------------------
# lookup_method_in_class
# ---------------------------------------------------------------------------


def test_lookup_method_in_class():
    method = _make_function("/repo/dog.py", "bark", parent_class="Dog")
    cls = _make_class("/repo/dog.py", "Dog", methods=[method])
    rf = _make_rf("/repo/dog.py", classes=[cls])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup_method_in_class("bark", "Dog")
    assert len(hits) == 1
    assert hits[0].parent_class == "Dog"


def test_lookup_method_in_class_wrong_class():
    method = _make_function("/repo/dog.py", "bark", parent_class="Dog")
    cls = _make_class("/repo/dog.py", "Dog", methods=[method])
    rf = _make_rf("/repo/dog.py", classes=[cls])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup_method_in_class("bark", "Cat")
    assert hits == []


# ---------------------------------------------------------------------------
# lookup_in_class_hierarchy (inheritance walk)
# ---------------------------------------------------------------------------


def test_hierarchy_walk_finds_parent_method():
    """Dog inherits bark from Animal — should be found via hierarchy walk."""
    speak = _make_function("/repo/animals.py", "speak", parent_class="Animal")
    animal = _make_class("/repo/animals.py", "Animal", methods=[speak])
    dog = _make_class("/repo/animals.py", "Dog", parents=["Animal"])
    rf = _make_rf("/repo/animals.py", classes=[animal, dog])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup_in_class_hierarchy("speak", "Dog")
    assert len(hits) == 1
    assert hits[0].parent_class == "Animal"


def test_hierarchy_walk_includes_self():
    """lookup_in_class_hierarchy includes Dog's own methods."""
    bark = _make_function("/repo/dog.py", "bark", parent_class="Dog")
    dog = _make_class("/repo/dog.py", "Dog", methods=[bark])
    rf = _make_rf("/repo/dog.py", classes=[dog])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup_in_class_hierarchy("bark", "Dog")
    assert len(hits) == 1


def test_hierarchy_walk_no_match():
    dog = _make_class("/repo/dog.py", "Dog")
    rf = _make_rf("/repo/dog.py", classes=[dog])
    idx = SymbolIndex.build([rf])

    hits = idx.lookup_in_class_hierarchy("nonexistent", "Dog")
    assert hits == []


# ---------------------------------------------------------------------------
# Import resolution
# ---------------------------------------------------------------------------


def test_resolve_imported_name_from_import():
    """from utils import calculate — should resolve to utils.calculate."""
    fn = _make_function("/repo/utils.py", "calculate")
    rf_utils = _make_rf("/repo/utils.py", functions=[fn])
    imp = Import(module="utils", imported_names=["calculate"])
    rf_main = _make_rf("/repo/main.py", imports=[imp])
    idx = SymbolIndex.build([rf_utils, rf_main])

    hits = idx.resolve_imported_name("calculate", "/repo/main.py")
    assert len(hits) == 1
    assert hits[0].name == "calculate"
    assert hits[0].file_path == "/repo/utils.py"


def test_resolve_imported_name_not_in_imports():
    fn = _make_function("/repo/utils.py", "calculate")
    rf_utils = _make_rf("/repo/utils.py", functions=[fn])
    rf_main = _make_rf("/repo/main.py")
    idx = SymbolIndex.build([rf_utils, rf_main])

    hits = idx.resolve_imported_name("calculate", "/repo/main.py")
    assert hits == []


def test_get_imports_returns_all():
    imp1 = Import(module="os", imported_names=[])
    imp2 = Import(module="pathlib", imported_names=["Path"])
    rf = _make_rf("/repo/main.py", imports=[imp1, imp2])
    idx = SymbolIndex.build([rf])

    imports = idx.get_imports("/repo/main.py")
    assert len(imports) == 2


def test_get_file_entries():
    fn = _make_function("/repo/utils.py", "calculate")
    rf = _make_rf("/repo/utils.py", functions=[fn])
    idx = SymbolIndex.build([rf])

    entries = idx.get_file_entries("/repo/utils.py")
    assert any(e.name == "calculate" for e in entries)


def test_all_entries():
    fn1 = _make_function("/repo/a.py", "foo")
    fn2 = _make_function("/repo/b.py", "bar")
    idx = SymbolIndex.build([
        _make_rf("/repo/a.py", functions=[fn1]),
        _make_rf("/repo/b.py", functions=[fn2]),
    ])
    names = {e.name for e in idx.all_entries()}
    assert "foo" in names
    assert "bar" in names
