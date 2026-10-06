"""
Pydantic schemas for graph entity and context responses.

These are clean API models derived from the analyzer's internal
``GraphEntity`` and ``CodeContext`` dataclasses.  The internal dataclasses
are never returned directly so the API surface is stable even if the
internal representation changes.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, computed_field


class EntityResponse(BaseModel):
    """A single code entity (Class, Function, Method, File, or Repository)."""

    id: str = Field(..., description="Stable SHA-256-derived entity ID.")
    label: str = Field(
        ...,
        description="Node type: 'Class', 'Function', 'Method', 'File', or 'Repository'.",
    )
    name: Optional[str] = Field(None, description="Entity name, e.g. 'calculate'.")
    file_path: Optional[str] = Field(None, description="Absolute path of the defining file.")
    language: Optional[str] = Field(None, description="Language: 'python' or 'java' (File nodes only).")
    start_line: Optional[int] = Field(None, description="Zero-based start line in the source file.")
    end_line: Optional[int] = Field(None, description="Zero-based end line in the source file.")
    return_type: Optional[str] = Field(None, description="Declared return type, if any.")
    parent_class: Optional[str] = Field(None, description="Enclosing class name (Method nodes only).")

    @computed_field
    @property
    def entity_type(self) -> Optional[str]:
        """Lowercase entity type derived from label for frontend compatibility."""
        return self.label.lower() if self.label else None

    model_config = {
        "json_schema_extra": {
            "example": {
                "id": "c9d94e3997625eea",
                "label": "Method",
                "entity_type": "method",
                "name": "bark",
                "file_path": "/repo/dog.py",
                "start_line": 5,
                "end_line": 9,
                "return_type": "str",
                "parent_class": "Dog",
            }
        }
    }

    @classmethod
    def from_graph_entity(cls, entity: Any) -> "EntityResponse":
        """Build from a ``GraphEntity`` dataclass."""
        props = entity.properties if hasattr(entity, "properties") else {}
        return cls(
            id=entity.id,
            label=entity.label,
            name=props.get("name"),
            file_path=props.get("file_path"),
            language=props.get("language"),
            start_line=props.get("start_line"),
            end_line=props.get("end_line"),
            return_type=props.get("return_type"),
            parent_class=props.get("parent_class"),
        )


class EntityListResponse(BaseModel):
    """A list of entities with an item count."""

    items: List[EntityResponse]
    count: int

    @classmethod
    def from_graph_entities(cls, entities: List[Any]) -> "EntityListResponse":
        items = [EntityResponse.from_graph_entity(e) for e in entities]
        return cls(items=items, count=len(items))


class CodeContextResponse(BaseModel):
    """Full code-context bundle for one entity.

    Returned by ``GET /graph/entity/{entity_id}/context``.
    """

    entity: Optional[EntityResponse] = None
    file: Optional[EntityResponse] = None
    parent_class: Optional[EntityResponse] = Field(
        None,
        alias="class",
        description="Enclosing class when the entity is a Method.",
    )
    methods: List[EntityResponse] = Field(
        default_factory=list,
        description="Methods when the entity is a Class.",
    )
    parents: List[EntityResponse] = Field(
        default_factory=list, description="Direct parent classes (INHERITS)."
    )
    children: List[EntityResponse] = Field(
        default_factory=list, description="Direct child classes (INHERITS)."
    )
    callers: List[EntityResponse] = Field(
        default_factory=list, description="Entities that directly call this entity."
    )
    callees: List[EntityResponse] = Field(
        default_factory=list, description="Entities this entity directly calls."
    )
    related_entities: List[EntityResponse] = Field(
        default_factory=list,
        description="All entities reachable within the requested depth.",
    )

    model_config = {"populate_by_name": True}

    @classmethod
    def from_code_context(cls, ctx: Any) -> "CodeContextResponse":
        """Build from a ``CodeContext`` dataclass."""

        def _opt(e: Any) -> Optional[EntityResponse]:
            return EntityResponse.from_graph_entity(e) if e is not None else None

        def _lst(entities: List[Any]) -> List[EntityResponse]:
            return [EntityResponse.from_graph_entity(e) for e in entities]

        return cls(
            entity=_opt(ctx.entity),
            file=_opt(ctx.file),
            parent_class=_opt(ctx.parent_class),
            methods=_lst(ctx.methods),
            parents=_lst(ctx.parents),
            children=_lst(ctx.children),
            callers=_lst(ctx.callers),
            callees=_lst(ctx.callees),
            related_entities=_lst(ctx.related_entities),
        )
