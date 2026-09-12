"""
Unit tests for analyzer.llm.prompt_builder.PromptBuilder.

No external services needed.
"""
from __future__ import annotations

import pytest

from analyzer.llm.prompt_builder import PromptBuilder
from analyzer.retrieval.graph_retriever import CodeContext, GraphEntity
from analyzer.retrieval.hybrid_retriever import HybridSearchResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_entity(
    eid: str = "e1",
    label: str = "Function",
    name: str = "calculate",
    file_path: str = "calc.py",
    start_line: int = 10,
    end_line: int = 20,
    return_type: str = None,
    parent_class: str = None,
) -> GraphEntity:
    props = {
        "name": name,
        "file_path": file_path,
        "start_line": start_line,
        "end_line": end_line,
    }
    if return_type:
        props["return_type"] = return_type
    if parent_class:
        props["parent_class"] = parent_class
    return GraphEntity(id=eid, label=label, properties=props)


def _make_context(entity: GraphEntity = None, **kwargs) -> CodeContext:
    if entity is None:
        entity = _make_entity()
    ctx = CodeContext()
    ctx.entity = entity
    for k, v in kwargs.items():
        setattr(ctx, k, v)
    return ctx


def _make_chunk(
    entity_id: str = "e1",
    entity_name: str = "calculate",
    file_path: str = "calc.py",
    score: float = 0.9,
    content: str = "def calculate(x): return x * 2",
) -> HybridSearchResult:
    return HybridSearchResult(
        entity_id=entity_id,
        entity_name=entity_name,
        file_path=file_path,
        entity_type="Function",
        language="python",
        score=score,
        vector_payload={"content": content},
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestPromptBuilderBasics:
    def setup_method(self):
        self.builder = PromptBuilder()

    def test_returns_two_strings(self):
        sys_p, usr_p = self.builder.build("q", None, [])
        assert isinstance(sys_p, str)
        assert isinstance(usr_p, str)

    def test_system_prompt_not_empty(self):
        sys_p, _ = self.builder.build("q", None, [])
        assert len(sys_p) > 50

    def test_system_prompt_contains_grounding_instruction(self):
        sys_p, _ = self.builder.build("q", None, [])
        assert "ONLY" in sys_p or "only" in sys_p.lower()

    def test_system_prompt_forbids_invention(self):
        sys_p, _ = self.builder.build("q", None, [])
        assert "invent" in sys_p.lower() or "fabricate" in sys_p.lower()

    def test_user_prompt_includes_question(self):
        _, usr_p = self.builder.build("What is the purpose of calculate?", None, [])
        assert "What is the purpose of calculate?" in usr_p

    def test_no_evidence_includes_fallback_message(self):
        _, usr_p = self.builder.build("q", None, [])
        assert "No relevant code evidence" in usr_p or "not have enough" in usr_p.lower()


class TestPromptBuilderGraphEvidence:
    def setup_method(self):
        self.builder = PromptBuilder()

    def test_graph_evidence_section_present(self):
        ctx = _make_context()
        _, usr_p = self.builder.build("q", ctx, [])
        assert "[Graph Evidence]" in usr_p

    def test_entity_name_in_graph_section(self):
        entity = _make_entity(name="myFunction")
        ctx = _make_context(entity)
        _, usr_p = self.builder.build("q", ctx, [])
        assert "myFunction" in usr_p

    def test_entity_file_path_in_graph_section(self):
        entity = _make_entity(file_path="src/payments.py")
        ctx = _make_context(entity)
        _, usr_p = self.builder.build("q", ctx, [])
        assert "src/payments.py" in usr_p

    def test_callers_listed(self):
        entity = _make_entity()
        callers = [_make_entity("c1", "Function", "invoker")]
        ctx = _make_context(entity, callers=callers)
        _, usr_p = self.builder.build("q", ctx, [])
        assert "invoker" in usr_p

    def test_callees_listed(self):
        entity = _make_entity()
        callees = [_make_entity("c2", "Function", "helper")]
        ctx = _make_context(entity, callees=callees)
        _, usr_p = self.builder.build("q", ctx, [])
        assert "helper" in usr_p

    def test_methods_listed_for_class(self):
        cls = _make_entity(label="Class", name="Calculator")
        methods = [
            _make_entity("m1", "Method", "add"),
            _make_entity("m2", "Method", "subtract"),
        ]
        ctx = _make_context(cls, methods=methods)
        _, usr_p = self.builder.build("q", ctx, [])
        assert "add" in usr_p
        assert "subtract" in usr_p

    def test_parents_listed(self):
        entity = _make_entity(label="Class", name="Dog")
        parents = [_make_entity("p1", "Class", "Animal")]
        ctx = _make_context(entity, parents=parents)
        _, usr_p = self.builder.build("q", ctx, [])
        assert "Animal" in usr_p

    def test_none_entity_context_skipped(self):
        ctx = CodeContext()  # entity is None
        _, usr_p = self.builder.build("q", ctx, [])
        assert "[Graph Evidence]" not in usr_p

    def test_return_type_included(self):
        entity = _make_entity(return_type="int")
        ctx = _make_context(entity)
        _, usr_p = self.builder.build("q", ctx, [])
        assert "int" in usr_p


class TestPromptBuilderSemanticEvidence:
    def setup_method(self):
        self.builder = PromptBuilder()

    def test_semantic_evidence_section_present(self):
        _, usr_p = self.builder.build("q", None, [_make_chunk()])
        assert "[Semantic Evidence]" in usr_p

    def test_chunk_entity_name_included(self):
        _, usr_p = self.builder.build("q", None, [_make_chunk(entity_name="process_payment")])
        assert "process_payment" in usr_p

    def test_chunk_file_path_included(self):
        _, usr_p = self.builder.build("q", None, [_make_chunk(file_path="payments/core.py")])
        assert "payments/core.py" in usr_p

    def test_chunk_score_included(self):
        _, usr_p = self.builder.build("q", None, [_make_chunk(score=0.876)])
        assert "0.876" in usr_p

    def test_snippet_included(self):
        chunk = _make_chunk(content="def foo(): return 42")
        _, usr_p = self.builder.build("q", None, [chunk])
        assert "def foo(): return 42" in usr_p

    def test_snippet_truncated_to_max_chars(self):
        long_code = "x = 1\n" * 1000
        builder = PromptBuilder(max_chunk_chars=50)
        _, usr_p = builder.build("q", None, [_make_chunk(content=long_code)])
        # Original code is 6000 chars but the prompt should contain far less
        assert len([c for c in usr_p if c == "\n"]) < 200

    def test_multiple_chunks_all_included(self):
        chunks = [
            _make_chunk("e1", "alpha"),
            _make_chunk("e2", "beta"),
            _make_chunk("e3", "gamma"),
        ]
        _, usr_p = self.builder.build("q", None, chunks)
        assert "alpha" in usr_p
        assert "beta" in usr_p
        assert "gamma" in usr_p

    def test_empty_chunks_uses_fallback(self):
        _, usr_p = self.builder.build("q", None, [])
        assert "[Semantic Evidence]" not in usr_p


class TestPromptBuilderBothEvidence:
    def test_both_sections_present_when_both_provided(self):
        ctx = _make_context()
        chunk = _make_chunk()
        _, usr_p = PromptBuilder().build("Explain this", ctx, [chunk])
        assert "[Graph Evidence]" in usr_p
        assert "[Semantic Evidence]" in usr_p

    def test_instructions_section_always_present(self):
        _, usr_p = PromptBuilder().build("q", None, [])
        # The instructions text must always be in the prompt
        assert "ONLY" in usr_p or "only" in usr_p.lower() or "Instructions" in usr_p
