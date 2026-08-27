"""
Unit tests for analyzer/chunking/chunker.py.

No external services required.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.chunking.chunker import (
    CodeChunk,
    CodeChunker,
    _chunk_id,
    _describe_class,
    _describe_function,
    chunk_repository_files,
)
from analyzer.models.code_intelligence import (
    Call,
    CodeClass,
    CodeFunction,
    EntityType,
    Parameter,
    RepositoryFile,
    ResolutionStatus,
    SourceLocation,
)


# ---------------------------------------------------------------------------
# CIM helpers
# ---------------------------------------------------------------------------

def _loc(s=0, e=5):
    return SourceLocation(start_line=s, end_line=e)


def _make_id(fp, q):
    return hashlib.sha256(f"{fp}::{q}".encode()).hexdigest()[:16]


def _fn(fp, name, parent=None, params=None, return_type=None, calls=None):
    fid = _make_id(fp, f"{parent}.{name}" if parent else name)
    etype = EntityType.METHOD if parent else EntityType.FUNCTION
    return CodeFunction(
        id=fid, entity_type=etype, name=name, file_path=fp,
        location=_loc(), parent_class=parent,
        parameters=params or [], return_type=return_type, calls=calls or [],
    )


def _cls(fp, name, parents=None, methods=None):
    return CodeClass(
        id=_make_id(fp, name), name=name, file_path=fp, location=_loc(),
        parent_classes=parents or [], methods=methods or [],
    )


def _rf(fp, language="python", classes=None, functions=None):
    return RepositoryFile(
        id=hashlib.md5(fp.encode()).hexdigest(),
        file_path=fp, language=language,
        classes=classes or [], functions=functions or [],
    )


def _resolved_call(callee, target_name):
    return Call(
        callee_name=callee, target_name=target_name,
        resolution_status=ResolutionStatus.RESOLVED,
    )


# ---------------------------------------------------------------------------
# _chunk_id helper
# ---------------------------------------------------------------------------

class TestChunkId:
    def test_deterministic(self):
        assert _chunk_id("abc") == _chunk_id("abc")

    def test_different_entity_different_chunk(self):
        assert _chunk_id("id1") != _chunk_id("id2")

    def test_is_16_chars(self):
        assert len(_chunk_id("test")) == 16

    def test_derived_from_entity_id(self):
        entity_id = "my_entity"
        expected = hashlib.sha256(f"{entity_id}:chunk".encode()).hexdigest()[:16]
        assert _chunk_id(entity_id) == expected


# ---------------------------------------------------------------------------
# _describe_function helper
# ---------------------------------------------------------------------------

class TestDescribeFunction:
    def test_includes_function_name(self):
        fn = _fn("/f.py", "calculate")
        desc = _describe_function(fn)
        assert "calculate" in desc

    def test_includes_method_word_for_method(self):
        fn = _fn("/f.py", "bark", parent="Dog")
        desc = _describe_function(fn)
        assert "Method" in desc

    def test_includes_function_word_for_function(self):
        fn = _fn("/f.py", "standalone")
        desc = _describe_function(fn)
        assert "Function" in desc

    def test_includes_parameters(self):
        params = [Parameter("x", "int"), Parameter("y", "int")]
        fn = _fn("/f.py", "add", params=params)
        desc = _describe_function(fn)
        assert "x" in desc and "y" in desc

    def test_includes_return_type(self):
        fn = _fn("/f.py", "calc", return_type="float")
        desc = _describe_function(fn)
        assert "float" in desc

    def test_includes_resolved_calls(self):
        calls = [_resolved_call("helper", "utils.helper")]
        fn = _fn("/f.py", "process", calls=calls)
        desc = _describe_function(fn)
        assert "utils.helper" in desc

    def test_qualified_name_for_method(self):
        fn = _fn("/f.py", "bark", parent="Dog")
        desc = _describe_function(fn)
        assert "Dog.bark" in desc


class TestDescribeClass:
    def test_includes_class_name(self):
        cls = _cls("/f.py", "Dog")
        desc = _describe_class(cls)
        assert "Dog" in desc

    def test_includes_parent_classes(self):
        cls = _cls("/f.py", "Dog", parents=["Animal", "Runnable"])
        desc = _describe_class(cls)
        assert "Animal" in desc and "Runnable" in desc

    def test_includes_method_names(self):
        methods = [_fn("/f.py", "bark", parent="Dog"), _fn("/f.py", "run", parent="Dog")]
        cls = _cls("/f.py", "Dog", methods=methods)
        desc = _describe_class(cls)
        assert "bark" in desc and "run" in desc


# ---------------------------------------------------------------------------
# CodeChunker — function chunks
# ---------------------------------------------------------------------------

class TestChunkerFunctions:
    def test_function_chunk_entity_type(self):
        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunks = CodeChunker("repo1").chunk_file(rf)
        fn_chunks = [c for c in chunks if c.entity_type == "function"]
        assert len(fn_chunks) == 1

    def test_function_chunk_entity_id_matches(self):
        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunks = CodeChunker("repo1").chunk_file(rf)
        assert chunks[0].entity_id == fn.id

    def test_function_chunk_id_deterministic(self):
        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        c1 = CodeChunker("repo1").chunk_file(rf)[0]
        c2 = CodeChunker("repo1").chunk_file(rf)[0]
        assert c1.chunk_id == c2.chunk_id

    def test_function_chunk_id_derived_from_entity(self):
        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunk = CodeChunker("repo1").chunk_file(rf)[0]
        assert chunk.chunk_id == _chunk_id(fn.id)

    def test_function_chunk_metadata_repository_id(self):
        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunk = CodeChunker("my_repo").chunk_file(rf)[0]
        assert chunk.repository_id == "my_repo"

    def test_function_chunk_file_path(self):
        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunk = CodeChunker("r").chunk_file(rf)[0]
        assert chunk.file_path == "/repo/utils.py"

    def test_function_chunk_language(self):
        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", language="python", functions=[fn])
        chunk = CodeChunker("r").chunk_file(rf)[0]
        assert chunk.language == "python"

    def test_function_chunk_entity_name(self):
        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunk = CodeChunker("r").chunk_file(rf)[0]
        assert chunk.entity_name == "calculate"

    def test_function_chunk_return_type_in_metadata(self):
        fn = _fn("/repo/utils.py", "calculate", return_type="int")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunk = CodeChunker("r").chunk_file(rf)[0]
        assert chunk.metadata.get("return_type") == "int"

    def test_function_chunk_content_not_empty(self):
        fn = _fn("/repo/utils.py", "calculate")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunk = CodeChunker("r").chunk_file(rf)[0]
        assert len(chunk.content) > 0


# ---------------------------------------------------------------------------
# CodeChunker — method chunks
# ---------------------------------------------------------------------------

class TestChunkerMethods:
    def test_method_entity_type(self):
        m = _fn("/repo/dog.py", "bark", parent="Dog")
        cls = _cls("/repo/dog.py", "Dog", methods=[m])
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        method_chunks = [c for c in chunks if c.entity_type == "method"]
        assert len(method_chunks) == 1

    def test_method_qualified_name(self):
        m = _fn("/repo/dog.py", "bark", parent="Dog")
        cls = _cls("/repo/dog.py", "Dog", methods=[m])
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        m_chunk = next(c for c in chunks if c.entity_type == "method")
        assert m_chunk.entity_name == "Dog.bark"

    def test_method_parent_class_in_metadata(self):
        m = _fn("/repo/dog.py", "bark", parent="Dog")
        cls = _cls("/repo/dog.py", "Dog", methods=[m])
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        m_chunk = next(c for c in chunks if c.entity_type == "method")
        assert m_chunk.metadata.get("parent_class") == "Dog"

    def test_method_entity_id_correct(self):
        m = _fn("/repo/dog.py", "bark", parent="Dog")
        cls = _cls("/repo/dog.py", "Dog", methods=[m])
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        m_chunk = next(c for c in chunks if c.entity_type == "method")
        assert m_chunk.entity_id == m.id


# ---------------------------------------------------------------------------
# CodeChunker — class chunks
# ---------------------------------------------------------------------------

class TestChunkerClasses:
    def test_class_chunk_created(self):
        cls = _cls("/repo/dog.py", "Dog")
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        class_chunks = [c for c in chunks if c.entity_type == "class"]
        assert len(class_chunks) == 1

    def test_class_chunk_entity_id(self):
        cls = _cls("/repo/dog.py", "Dog")
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        c_chunk = next(c for c in chunks if c.entity_type == "class")
        assert c_chunk.entity_id == cls.id

    def test_class_chunk_entity_name(self):
        cls = _cls("/repo/dog.py", "Dog")
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        c_chunk = next(c for c in chunks if c.entity_type == "class")
        assert c_chunk.entity_name == "Dog"

    def test_class_with_methods_produces_both(self):
        m = _fn("/repo/dog.py", "bark", parent="Dog")
        cls = _cls("/repo/dog.py", "Dog", methods=[m])
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        types = {c.entity_type for c in chunks}
        assert "class" in types and "method" in types

    def test_class_method_count_in_metadata(self):
        m1 = _fn("/repo/dog.py", "bark", parent="Dog")
        m2 = _fn("/repo/dog.py", "run", parent="Dog")
        cls = _cls("/repo/dog.py", "Dog", methods=[m1, m2])
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        c_chunk = next(c for c in chunks if c.entity_type == "class")
        assert c_chunk.metadata.get("method_count") == 2

    def test_class_parent_classes_in_metadata(self):
        cls = _cls("/repo/dog.py", "Dog", parents=["Animal", "Runnable"])
        rf = _rf("/repo/dog.py", classes=[cls])
        chunks = CodeChunker("r").chunk_file(rf)
        c_chunk = next(c for c in chunks if c.entity_type == "class")
        assert "Animal" in c_chunk.metadata.get("parent_classes", "")


# ---------------------------------------------------------------------------
# File fallback chunks
# ---------------------------------------------------------------------------

class TestChunkerFileFallback:
    def test_file_fallback_when_no_entities(self):
        rf = _rf("/repo/empty.py")
        chunks = CodeChunker("r", include_file_chunks=True).chunk_file(rf)
        assert len(chunks) == 1
        assert chunks[0].entity_type == "file"

    def test_no_fallback_when_disabled(self):
        rf = _rf("/repo/empty.py")
        chunks = CodeChunker("r", include_file_chunks=False).chunk_file(rf)
        assert chunks == []

    def test_fallback_entity_id_is_file_id(self):
        rf = _rf("/repo/empty.py")
        chunks = CodeChunker("r", include_file_chunks=True).chunk_file(rf)
        assert chunks[0].entity_id == rf.id

    def test_fallback_chunk_id_deterministic(self):
        rf = _rf("/repo/empty.py")
        c1 = CodeChunker("r").chunk_file(rf)[0]
        c2 = CodeChunker("r").chunk_file(rf)[0]
        assert c1.chunk_id == c2.chunk_id

    def test_no_fallback_when_entities_exist(self):
        fn = _fn("/repo/utils.py", "calc")
        rf = _rf("/repo/utils.py", functions=[fn])
        chunks = CodeChunker("r", include_file_chunks=True).chunk_file(rf)
        file_chunks = [c for c in chunks if c.entity_type == "file"]
        assert file_chunks == []


# ---------------------------------------------------------------------------
# chunk_repository_files convenience function
# ---------------------------------------------------------------------------

class TestChunkRepositoryFiles:
    def test_chunks_all_files(self):
        fn1 = _fn("/a.py", "alpha")
        fn2 = _fn("/b.py", "beta")
        chunks = chunk_repository_files(
            [_rf("/a.py", functions=[fn1]), _rf("/b.py", functions=[fn2])],
            repository_id="repo1",
        )
        names = {c.entity_name for c in chunks}
        assert "alpha" in names and "beta" in names

    def test_empty_repo_files(self):
        chunks = chunk_repository_files([], repository_id="repo1")
        assert chunks == []

    def test_repository_id_propagated(self):
        fn = _fn("/a.py", "calc")
        chunks = chunk_repository_files([_rf("/a.py", functions=[fn])], "my_repo")
        assert all(c.repository_id == "my_repo" for c in chunks)


# ---------------------------------------------------------------------------
# CodeChunk.to_payload
# ---------------------------------------------------------------------------

class TestCodeChunkPayload:
    def test_to_payload_contains_all_keys(self):
        fn = _fn("/repo/utils.py", "calculate", return_type="int")
        chunk = CodeChunker("repo1").chunk_file(_rf("/repo/utils.py", functions=[fn]))[0]
        payload = chunk.to_payload()
        for key in ("chunk_id", "entity_id", "repository_id", "file_id",
                    "file_path", "language", "entity_type", "entity_name",
                    "start_line", "end_line"):
            assert key in payload, f"Missing key: {key}"

    def test_to_payload_metadata_merged(self):
        fn = _fn("/repo/utils.py", "calculate", return_type="int")
        chunk = CodeChunker("repo1").chunk_file(_rf("/repo/utils.py", functions=[fn]))[0]
        payload = chunk.to_payload()
        assert payload.get("return_type") == "int"

    def test_different_entities_different_chunk_ids(self):
        fn1 = _fn("/repo/a.py", "alpha")
        fn2 = _fn("/repo/b.py", "beta")
        chunks1 = CodeChunker("r").chunk_file(_rf("/repo/a.py", functions=[fn1]))
        chunks2 = CodeChunker("r").chunk_file(_rf("/repo/b.py", functions=[fn2]))
        assert chunks1[0].chunk_id != chunks2[0].chunk_id
