"""
Grounded prompt builder for LegacyLens RAG pipeline.

Constructs prompts that instruct the LLM to answer exclusively from
retrieved code evidence. If evidence is insufficient the model is
explicitly told to acknowledge uncertainty rather than speculate.
"""
from __future__ import annotations

import textwrap
from typing import List, Optional, Tuple

from analyzer.retrieval.graph_retriever import CodeContext
from analyzer.retrieval.hybrid_retriever import HybridSearchResult

_SYSTEM_PROMPT = textwrap.dedent("""\
    You are a software engineering assistant specialising in legacy codebase analysis.
    Your job is to explain code entities and answer questions about a software project.

    CRITICAL RULES — follow them without exception:
    1. Answer ONLY from the evidence provided in the [Graph Evidence] and
       [Semantic Evidence] sections below.
    2. Do NOT invent, guess, or fabricate function behaviour, business logic,
       dependencies, or intent.
    3. If the evidence is insufficient to answer the question, say so clearly:
       "Based on the available evidence I cannot determine [X]."
    4. Do NOT claim a function or class does something unless you have direct
       evidence of it in the supplied context.
    5. Be concise and clear. Use plain language. Avoid unnecessary jargon.
    6. When citing specific evidence, mention the entity name and file path.
""")


class PromptBuilder:
    """Build grounded LLM prompts from retrieved evidence.

    Parameters
    ----------
    max_chunk_chars:
        Maximum characters to include per semantic chunk snippet.
        Keeps prompts within token limits. Default: 500.
    """

    def __init__(self, max_chunk_chars: int = 500) -> None:
        self._max_chunk_chars = max_chunk_chars

    def build(
        self,
        question: str,
        graph_context: Optional[CodeContext],
        semantic_chunks: List[HybridSearchResult],
    ) -> Tuple[str, str]:
        """Build a (system_prompt, user_prompt) pair.

        Parameters
        ----------
        question:
            The natural-language question from the user.
        graph_context:
            Graph context from GraphRetriever.get_code_context(), or None.
        semantic_chunks:
            Semantic search hits from HybridRetriever.

        Returns
        -------
        tuple[str, str]
            (system_prompt, user_prompt) ready for the LLM.
        """
        sections: List[str] = []

        # --- Graph evidence ---
        if graph_context is not None and graph_context.entity is not None:
            sections.append(self._format_graph_context(graph_context))

        # --- Semantic evidence ---
        if semantic_chunks:
            sections.append(self._format_semantic_chunks(semantic_chunks))

        if not sections:
            evidence_block = (
                "[Evidence]\n"
                "No relevant code evidence was found in the indexed repository.\n\n"
                "You MUST respond: "
                "\"I don't have enough information to answer this question "
                "based on the available codebase evidence.\""
            )
        else:
            evidence_block = "\n\n".join(sections)

        user_prompt = (
            f"[Question]\n{question}\n\n"
            f"{evidence_block}\n\n"
            "[Instructions]\n"
            "Answer the question using ONLY the evidence provided above. "
            "If the evidence is insufficient, clearly state what you cannot determine. "
            "Do not invent any behaviour, dependencies, or business logic."
        )

        return _SYSTEM_PROMPT, user_prompt

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _format_graph_context(self, ctx: CodeContext) -> str:
        """Format a CodeContext into a readable evidence section."""
        entity = ctx.entity
        lines: List[str] = ["[Graph Evidence]"]

        name = entity.name or entity.id
        label = entity.label
        file_path = entity.file_path or "unknown"
        start = entity.start_line
        end = entity.end_line
        loc = f" (lines {start}-{end})" if start is not None and end is not None else ""
        lines.append(f"Entity: {name} ({label}, {file_path}{loc})")

        if entity.return_type:
            lines.append(f"Return type: {entity.return_type}")
        if entity.parent_class:
            lines.append(f"Parent class: {entity.parent_class}")
        if ctx.file:
            lang = ctx.file.language or "unknown"
            lines.append(f"Language: {lang}")
        if ctx.parent_class:
            lines.append(f"Defined in class: {ctx.parent_class.name}")
        if ctx.methods:
            names = [m.name for m in ctx.methods if m.name]
            lines.append(f"Methods: {', '.join(names)}")
        if ctx.parents:
            names = [p.name for p in ctx.parents if p.name]
            lines.append(f"Inherits from: {', '.join(names)}")
        if ctx.children:
            names = [c.name for c in ctx.children if c.name]
            lines.append(f"Extended by: {', '.join(names)}")
        if ctx.callers:
            names = [c.name for c in ctx.callers if c.name]
            lines.append(f"Called by: {', '.join(names)}")
        if ctx.callees:
            names = [c.name for c in ctx.callees if c.name]
            lines.append(f"Calls: {', '.join(names)}")
        if ctx.related_entities:
            names = [e.name for e in ctx.related_entities if e.name]
            if names:
                lines.append(f"Related entities: {', '.join(names[:10])}")

        return "\n".join(lines)

    def _format_semantic_chunks(self, chunks: List[HybridSearchResult]) -> str:
        """Format semantic search hits into a readable evidence section."""
        lines: List[str] = ["[Semantic Evidence]"]
        for i, chunk in enumerate(chunks, start=1):
            name = chunk.entity_name or chunk.entity_id
            etype = chunk.entity_type or "unknown"
            fpath = chunk.file_path or "unknown"
            score = f"{chunk.score:.3f}" if chunk.score is not None else "n/a"
            lines.append(f"\nChunk {i}: {name} ({etype}, {fpath}, score={score})")

            # Code snippet from vector payload
            snippet = (chunk.vector_payload or {}).get("content", "") or ""
            if snippet:
                snippet = snippet[: self._max_chunk_chars]
                lines.append(f"```\n{snippet}\n```")

            # Graph sub-context if available
            if chunk.context and chunk.context.entity is not None:
                sub = chunk.context
                if sub.callers:
                    cnames = [c.name for c in sub.callers if c.name]
                    lines.append(f"  Called by: {', '.join(cnames)}")
                if sub.callees:
                    cnames = [c.name for c in sub.callees if c.name]
                    lines.append(f"  Calls: {', '.join(cnames)}")

        return "\n".join(lines)