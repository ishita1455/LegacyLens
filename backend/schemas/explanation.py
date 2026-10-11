"""
Pydantic schemas for the POST /explain/{entity_id} endpoint.

These are clean API models — internal dataclasses (ExplanationResult,
SourceReference) are never returned directly.
"""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class ExplainRequest(BaseModel):
    """Request body for POST /explain/{entity_id}.

    All fields are optional. When query is absent, the service generates
    a default description from the entity's name.
    """

    query: Optional[str] = Field(
        default=None,
        description="Natural-language question about the entity.",
    )
    depth: int = Field(
        default=2,
        ge=1,
        le=5,
        description="Graph traversal depth (1-5). Default: 2.",
    )
    limit: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum semantic search results (1-20). Default: 5.",
    )
    repository_id: Optional[str] = Field(
        default=None,
        description="Optional: restrict semantic search to this repository.",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "query": "What does this function do?",
                    "depth": 2,
                    "limit": 5,
                }
            ]
        }
    }


class SourceReferenceResponse(BaseModel):
    """A single piece of evidence used in generating the explanation."""

    source: str = Field(
        ...,
        description="Evidence source: 'graph' (Neo4j) or 'vector' (Qdrant).",
    )
    entity_id: Optional[str] = Field(None, description="Entity ID.")
    entity_name: Optional[str] = Field(None, description="Entity name.")
    entity_type: Optional[str] = Field(
        None, description="Entity type (Function, Method, Class, etc.)."
    )
    file_path: Optional[str] = Field(None, description="Source file path.")
    score: Optional[float] = Field(
        None, description="Cosine similarity score (vector sources only)."
    )
    chunk_id: Optional[str] = Field(
        None, description="Chunk ID (vector sources only)."
    )

    @classmethod
    def from_source_reference(cls, src: object) -> "SourceReferenceResponse":
        """Build from a SourceReference dataclass."""
        return cls(
            source=src.source,
            entity_id=src.entity_id,
            entity_name=src.entity_name,
            entity_type=src.entity_type,
            file_path=src.file_path,
            score=src.score,
            chunk_id=src.chunk_id,
        )


class EntitySummary(BaseModel):
    """Summary of a graph entity (caller, callee, or related entity)."""

    id: str = Field(..., description="Entity ID in Neo4j.")
    name: str = Field(..., description="Entity name (e.g., function/class name).")
    label: str = Field(..., description="Neo4j label (Function, Method, Class, etc.).")
    file_path: Optional[str] = Field(None, description="Source file path.")


class CodeContextPayload(BaseModel):
    """Code context for the explained entity."""

    callers: List[EntitySummary] = Field(
        default_factory=list,
        description="Functions/methods that call this entity.",
    )
    callees: List[EntitySummary] = Field(
        default_factory=list,
        description="Functions/methods called by this entity.",
    )
    related: List[EntitySummary] = Field(
        default_factory=list,
        description="Related entities (e.g., same class, imports).",
    )


class ExplanationResponse(BaseModel):
    """Structured explanation response from POST /explain/{entity_id}."""

    entity_id: Optional[str] = Field(None, description="The explained entity's ID.")
    entity_name: Optional[str] = Field(None, description="Entity name.")
    entity_type: Optional[str] = Field(None, description="Entity type label.")
    explanation: str = Field(..., description="LLM-generated source-grounded explanation.")
    query: str = Field(..., description="The question that was answered.")
    sources: List[SourceReferenceResponse] = Field(
        default_factory=list,
        description="Evidence items supplied to the LLM.",
    )
    model: str = Field(..., description="LLM model used to generate the explanation.")
    grounded: bool = Field(
        ...,
        description="True when at least one evidence item was found.",
    )
    context: Optional[CodeContextPayload] = Field(
        None,
        description="Code context with callers, callees, and related entities.",
    )

    @classmethod
    def from_explanation_result(cls, result: object) -> "ExplanationResponse":
        """Build from an ExplanationResult dataclass."""
        # Map CodeContext to CodeContextPayload if present
        context_payload = None
        if result.context is not None:
            context_payload = CodeContextPayload(
                callers=[
                    EntitySummary(
                        id=entity.id,
                        name=entity.properties.get("name", ""),
                        label=entity.label,
                        file_path=entity.properties.get("file_path"),
                    )
                    for entity in result.context.callers
                ],
                callees=[
                    EntitySummary(
                        id=entity.id,
                        name=entity.properties.get("name", ""),
                        label=entity.label,
                        file_path=entity.properties.get("file_path"),
                    )
                    for entity in result.context.callees
                ],
                related=[
                    EntitySummary(
                        id=entity.id,
                        name=entity.properties.get("name", ""),
                        label=entity.label,
                        file_path=entity.properties.get("file_path"),
                    )
                    for entity in result.context.related_entities
                ],
            )
        
        return cls(
            entity_id=result.entity_id,
            entity_name=result.entity_name,
            entity_type=result.entity_type,
            explanation=result.explanation,
            query=result.query,
            sources=[
                SourceReferenceResponse.from_source_reference(s)
                for s in result.sources
            ],
            model=result.model,
            grounded=result.grounded,
            context=context_payload,
        )
