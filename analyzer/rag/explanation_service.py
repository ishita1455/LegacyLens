"""
RAG orchestration service for LegacyLens Step 10.

Combines graph retrieval (GraphRetriever), semantic search (HybridRetriever),
grounded prompt building (PromptBuilder), and LLM completion (LLMClient) to
produce source-grounded code explanations.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List, Optional

from analyzer.llm.client import LLMClient, LLMError, LLMConfigError
from analyzer.llm.prompt_builder import PromptBuilder
from analyzer.retrieval.graph_retriever import CodeContext, GraphRetriever
from analyzer.retrieval.hybrid_retriever import HybridRetriever, HybridSearchResult

logger = logging.getLogger(__name__)


class EntityNotFoundError(Exception):
    """Raised when the requested entity_id is not found in Neo4j."""


@dataclass
class SourceReference:
    """A single piece of retrieved evidence used in an explanation."""
    source: str               # "graph" | "vector"
    entity_id: Optional[str] = None
    entity_name: Optional[str] = None
    entity_type: Optional[str] = None
    file_path: Optional[str] = None
    score: Optional[float] = None
    chunk_id: Optional[str] = None


@dataclass
class ExplanationResult:
    """Structured output of the explanation pipeline."""
    entity_id: Optional[str]
    entity_name: Optional[str]
    entity_type: Optional[str]
    explanation: str
    query: str
    sources: List[SourceReference] = field(default_factory=list)
    model: str = ""
    grounded: bool = True
    context: Optional[CodeContext] = None


class ExplanationService:
    """Orchestrate the full RAG -> LLM explanation pipeline.

    Parameters
    ----------
    graph_retriever:
        Connected GraphRetriever (wraps Neo4j).
    hybrid_retriever:
        Initialised HybridRetriever (wraps Qdrant + embeddings + graph).
    llm_client:
        Configured LLMClient.
    prompt_builder:
        PromptBuilder instance.
    """

    def __init__(
        self,
        graph_retriever: GraphRetriever,
        hybrid_retriever: HybridRetriever,
        llm_client: LLMClient,
        prompt_builder: PromptBuilder,
    ) -> None:
        self._graph = graph_retriever
        self._hybrid = hybrid_retriever
        self._llm = llm_client
        self._prompt = prompt_builder

    def explain(
        self,
        entity_id: str,
        query: str = "",
        repository_id: Optional[str] = None,
        depth: int = 2,
        limit: int = 5,
    ) -> ExplanationResult:
        """Run the full explanation pipeline for an entity.

        Parameters
        ----------
        entity_id:
            Stable entity ID from the Neo4j graph.
        query:
            Optional natural-language question. Defaults to a generic
            description if empty.
        repository_id:
            Optional repository filter for semantic search.
        depth:
            Graph traversal depth (1-5).
        limit:
            Number of semantic search results (1-20).

        Returns
        -------
        ExplanationResult
            Structured explanation with provenance sources.

        Raises
        ------
        EntityNotFoundError
            When entity_id is not found in Neo4j.
        LLMConfigError
            When the LLM API key is not configured.
        LLMError
            When the LLM API call fails.
        """
        sources: List[SourceReference] = []

        # 1. Graph retrieval
        graph_context: Optional[CodeContext] = None
        entity_name: Optional[str] = None
        entity_type: Optional[str] = None

        try:
            graph_context = self._graph.get_code_context(entity_id, max_depth=depth)
            if graph_context.entity is None:
                raise EntityNotFoundError(
                    f"Entity '{entity_id}' not found in the graph."
                )
            e = graph_context.entity
            entity_name = e.name
            entity_type = e.label
            sources.append(SourceReference(
                source="graph",
                entity_id=e.id,
                entity_name=e.name,
                entity_type=e.label,
                file_path=e.file_path,
            ))
        except EntityNotFoundError:
            raise
        except Exception as exc:
            # Connection errors etc. — degrade gracefully
            logger.warning("Graph retrieval failed for entity '%s': %s", entity_id, exc)

        # 2. Semantic retrieval — use query or entity name as search text
        semantic_chunks: List[HybridSearchResult] = []
        search_query = query or entity_name or entity_id
        try:
            semantic_chunks = self._hybrid.search(
                query=search_query,
                limit=limit,
                repository_id=repository_id,
                graph_depth=depth,
            )
            for chunk in semantic_chunks:
                snippet = (chunk.vector_payload or {}).get("content", "")
                if snippet:
                    snippet = snippet[:500]
                sources.append(SourceReference(
                    source="vector",
                    entity_id=chunk.entity_id,
                    entity_name=chunk.entity_name,
                    entity_type=chunk.entity_type,
                    file_path=chunk.file_path,
                    score=chunk.score,
                    chunk_id=(chunk.vector_payload or {}).get("chunk_id"),
                ))
        except Exception as exc:
            logger.warning("Semantic retrieval failed: %s", exc)
            # Degrade gracefully — continue without semantic chunks

        # 3. Build grounded prompt
        effective_query = query or f"Explain the code entity: {entity_name or entity_id}"
        system_prompt, user_prompt = self._prompt.build(
            question=effective_query,
            graph_context=graph_context,
            semantic_chunks=semantic_chunks,
        )

        # 4. Call LLM (raises LLMConfigError / LLMError on failure)
        explanation_text = self._llm.complete(
            user_prompt=user_prompt,
            system_prompt=system_prompt,
        )

        grounded = bool(sources)

        return ExplanationResult(
            entity_id=entity_id,
            entity_name=entity_name,
            entity_type=entity_type,
            explanation=explanation_text,
            query=effective_query,
            sources=sources,
            model=self._llm._config.model,
            grounded=grounded,
            context=graph_context,
        )

    def extract_business_rules(
        self,
        entity_id: str,
        repository_id: Optional[str] = None,
        depth: int = 2,
        limit: int = 10,
    ) -> ExplanationResult:
        """Extract business rules and logic from a code entity.

        Parameters
        ----------
        entity_id:
            Stable entity ID from the Neo4j graph.
        repository_id:
            Optional repository filter for semantic search.
        depth:
            Graph traversal depth (1-5).
        limit:
            Number of semantic search results (1-20).

        Returns
        -------
        ExplanationResult
            Business rules and logic patterns extracted from the code.
        """
        query = (
            "Extract and list all business rules, validation logic, "
            "decision criteria, and domain-specific constraints implemented "
            "in this code. Focus on WHAT the code enforces, not HOW it works."
        )
        return self.explain(
            entity_id=entity_id,
            query=query,
            repository_id=repository_id,
            depth=depth,
            limit=limit,
        )

    def analyze_change_impact(
        self,
        entity_id: str,
        repository_id: Optional[str] = None,
        depth: int = 3,
        limit: int = 15,
    ) -> ExplanationResult:
        """Analyze potential impact of changing a code entity.

        Parameters
        ----------
        entity_id:
            Stable entity ID from the Neo4j graph.
        repository_id:
            Optional repository filter for semantic search.
        depth:
            Graph traversal depth (1-5). Default 3 for broader impact.
        limit:
            Number of semantic search results (1-20).

        Returns
        -------
        ExplanationResult
            Analysis of what would be affected by changing this entity.
        """
        query = (
            "Analyze the change impact: if this code entity were modified, "
            "what other parts of the system would be affected? List all "
            "direct and indirect dependents, potential breaking changes, "
            "and areas that would need testing. Be specific about file paths "
            "and entity names."
        )
        return self.explain(
            entity_id=entity_id,
            query=query,
            repository_id=repository_id,
            depth=depth,
            limit=limit,
        )
