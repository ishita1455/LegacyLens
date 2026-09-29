"""
Graph Retrieval Layer.

``GraphRetriever`` is a read-only facade over the Neo4j knowledge graph
produced by :mod:`analyzer.graph.builder`.  Every method uses parameterised
Cypher and the ``execute_read`` transaction so no write operations are ever
issued accidentally.

Architecture
------------
The retriever is intentionally thin: it translates high-level Python calls
into Cypher queries, maps the raw dict rows into typed result objects, and
returns them.  No caching, no business logic — just clean reads.

Result types
------------
``GraphEntity``
    A single node from the graph (Repository, File, Class, Function, Method).
    All properties are surfaced as a plain dict plus the node ``label``.

``GraphRelationship``
    A directed edge: ``source_id → target_id`` with a ``rel_type`` and
    optional ``properties`` dict.

``CodeContext``
    A structured bundle of ``GraphEntity`` objects collected for one entity:
    the entity itself, its file, its class (if a method), its methods (if a
    class), its parents/children in the inheritance hierarchy, and its
    callers/callees in the call graph.

Query semantics
---------------
All queries respect the graph schema defined in :mod:`analyzer.graph.schema`:

    (:Repository)-[:CONTAINS]->(:File)
    (:File)-[:DEFINES]->(:Class|:Function|:Method)
    (:Class)-[:CONTAINS]->(:Method)
    (:Function|:Method)-[:CALLS]->(:Function|:Method)
    (:Class)-[:INHERITS]->(:Class)

No new relationship types are introduced.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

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

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Result dataclasses
# ---------------------------------------------------------------------------


@dataclass
class GraphEntity:
    """A single node retrieved from the graph.

    Attributes
    ----------
    id:
        Stable SHA-256-derived entity ID.
    label:
        Neo4j node label: ``"Repository"``, ``"File"``, ``"Class"``,
        ``"Function"``, or ``"Method"``.
    properties:
        All node properties as a plain dict (``name``, ``file_path``,
        ``start_line``, etc.).
    """

    id: str
    label: str
    properties: Dict[str, Any] = field(default_factory=dict)

    # Convenience accessors -------------------------------------------------

    @property
    def name(self) -> Optional[str]:
        return self.properties.get("name")

    @property
    def file_path(self) -> Optional[str]:
        return self.properties.get("file_path")

    @property
    def language(self) -> Optional[str]:
        return self.properties.get("language")

    @property
    def start_line(self) -> Optional[int]:
        return self.properties.get("start_line")

    @property
    def end_line(self) -> Optional[int]:
        return self.properties.get("end_line")

    @property
    def return_type(self) -> Optional[str]:
        return self.properties.get("return_type")

    @property
    def parent_class(self) -> Optional[str]:
        return self.properties.get("parent_class")


@dataclass
class GraphRelationship:
    """A directed relationship between two graph entities.

    Attributes
    ----------
    source_id:
        ID of the source (start) node.
    target_id:
        ID of the target (end) node.
    rel_type:
        Relationship type string, e.g. ``"CALLS"`` or ``"INHERITS"``.
    properties:
        Any relationship-level properties (currently none in this schema).
    """

    source_id: str
    target_id: str
    rel_type: str
    properties: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CodeContext:
    """A structured context bundle for one code entity.

    Used as input to the LLM explanation layer (Step 7).

    Attributes
    ----------
    entity:
        The primary entity being described.
    file:
        The File node that defines (or contains) the entity.
    parent_class:
        The Class node if the entity is a Method; ``None`` otherwise.
    methods:
        Methods belonging to the entity when the entity is a Class.
    parents:
        Direct parent classes (via INHERITS) when the entity is a Class.
    children:
        Direct child classes (via INHERITS) when the entity is a Class.
    callers:
        Entities that call this entity (incoming CALLS edges).
    callees:
        Entities called by this entity (outgoing CALLS edges).
    related_entities:
        Additional entities collected up to ``max_depth`` hops away.
    """

    entity: Optional[GraphEntity] = None
    file: Optional[GraphEntity] = None
    parent_class: Optional[GraphEntity] = None
    methods: List[GraphEntity] = field(default_factory=list)
    parents: List[GraphEntity] = field(default_factory=list)
    children: List[GraphEntity] = field(default_factory=list)
    callers: List[GraphEntity] = field(default_factory=list)
    callees: List[GraphEntity] = field(default_factory=list)
    related_entities: List[GraphEntity] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Return a plain dictionary representation suitable for serialisation."""
        def _e(e: Optional[GraphEntity]) -> Optional[Dict]:
            if e is None:
                return None
            return {"id": e.id, "label": e.label, **e.properties}

        def _list(entities: List[GraphEntity]) -> List[Dict]:
            return [{"id": e.id, "label": e.label, **e.properties} for e in entities]

        return {
            "entity": _e(self.entity),
            "file": _e(self.file),
            "class": _e(self.parent_class),
            "methods": _list(self.methods),
            "parents": _list(self.parents),
            "children": _list(self.children),
            "callers": _list(self.callers),
            "callees": _list(self.callees),
            "related_entities": _list(self.related_entities),
        }


# ---------------------------------------------------------------------------
# GraphRetriever
# ---------------------------------------------------------------------------


class GraphRetriever:
    """Read-only query facade for the LegacyLens Neo4j graph.

    Parameters
    ----------
    client:
        A connected :class:`~analyzer.graph.neo4j_client.Neo4jClient`.
        The retriever calls ``execute_read`` exclusively — no writes are
        ever issued.
    """

    def __init__(self, client) -> None:  # type: ignore[annotation]
        self._client = client

    # ------------------------------------------------------------------
    # Single-entity retrieval
    # ------------------------------------------------------------------

    def list_repositories(self) -> List[GraphEntity]:
        """Return all Repository nodes in the graph.

        Returns
        -------
        List[GraphEntity]
            All repositories.
        """
        query = """
        MATCH (r:Repository)
        RETURN r.id AS id, r.name AS name
        ORDER BY r.name
        """
        rows = self._client.execute_query(query, {})
        return [
            GraphEntity(
                id=row["id"],
                label=LABEL_REPOSITORY,
                properties={"name": row.get("name")}
            ) 
            for row in rows
        ]

    def list_all_entities(self, repository_id: Optional[str] = None) -> List[GraphEntity]:
        """Return all entities (Function, Method, Class) in the graph.

        Parameters
        ----------
        repository_id : Optional[str]
            If provided, filter entities by repository.

        Returns
        -------
        List[GraphEntity]
            All entities matching the filter.
        """
        if repository_id:
            query = f"""
            MATCH (r:{LABEL_REPOSITORY} {{id: $repo_id}})-[:{REL_CONTAINS}]->(f:{LABEL_FILE})-[:{REL_DEFINES}]->(e)
            WHERE e:{LABEL_FUNCTION} OR e:{LABEL_METHOD} OR e:{LABEL_CLASS}
            RETURN e.id AS id, labels(e)[0] AS label,
                   e.name AS name, e.file_path AS file_path,
                   e.start_line AS start_line, e.end_line AS end_line,
                   e.return_type AS return_type, e.parent_class AS parent_class
            ORDER BY e.file_path, e.start_line
            """
            params = {"repo_id": repository_id}
        else:
            query = f"""
            MATCH (e)
            WHERE e:{LABEL_FUNCTION} OR e:{LABEL_METHOD} OR e:{LABEL_CLASS}
            RETURN e.id AS id, labels(e)[0] AS label,
                   e.name AS name, e.file_path AS file_path,
                   e.start_line AS start_line, e.end_line AS end_line,
                   e.return_type AS return_type, e.parent_class AS parent_class
            ORDER BY e.file_path, e.start_line
            """
            params = {}

        rows = self._client.execute_query(query, params)
        return [self._row_to_entity(r, r["label"]) for r in rows]

    def get_repository(self, repository_id: str) -> Optional[GraphEntity]:
        """Return the Repository node with *repository_id*, or ``None``."""
        rows = self._client.execute_read(
            f"MATCH (r:{LABEL_REPOSITORY} {{id: $id}}) "
            "RETURN r.id AS id, r.name AS name",
            {"id": repository_id},
        )
        if not rows:
            return None
        row = rows[0]
        return GraphEntity(
            id=row["id"],
            label=LABEL_REPOSITORY,
            properties={"name": row.get("name")},
        )

    def get_file(self, file_id: str) -> Optional[GraphEntity]:
        """Return the File node with *file_id*, or ``None``."""
        rows = self._client.execute_read(
            f"MATCH (f:{LABEL_FILE} {{id: $id}}) "
            "RETURN f.id AS id, f.file_path AS file_path, f.language AS language",
            {"id": file_id},
        )
        if not rows:
            return None
        row = rows[0]
        return GraphEntity(
            id=row["id"],
            label=LABEL_FILE,
            properties={"file_path": row.get("file_path"), "language": row.get("language")},
        )

    def get_class(self, class_id: str) -> Optional[GraphEntity]:
        """Return the Class node with *class_id*, or ``None``."""
        rows = self._client.execute_read(
            f"MATCH (c:{LABEL_CLASS} {{id: $id}}) "
            "RETURN c.id AS id, c.name AS name, c.file_path AS file_path, "
            "       c.start_line AS start_line, c.end_line AS end_line",
            {"id": class_id},
        )
        if not rows:
            return None
        return self._row_to_entity(rows[0], LABEL_CLASS)

    def get_function(self, function_id: str) -> Optional[GraphEntity]:
        """Return the Function node with *function_id*, or ``None``."""
        rows = self._client.execute_read(
            f"MATCH (f:{LABEL_FUNCTION} {{id: $id}}) "
            "RETURN f.id AS id, f.name AS name, f.file_path AS file_path, "
            "       f.start_line AS start_line, f.end_line AS end_line, "
            "       f.return_type AS return_type",
            {"id": function_id},
        )
        if not rows:
            return None
        return self._row_to_entity(rows[0], LABEL_FUNCTION)

    def get_method(self, method_id: str) -> Optional[GraphEntity]:
        """Return the Method node with *method_id*, or ``None``."""
        rows = self._client.execute_read(
            f"MATCH (m:{LABEL_METHOD} {{id: $id}}) "
            "RETURN m.id AS id, m.name AS name, m.file_path AS file_path, "
            "       m.parent_class AS parent_class, "
            "       m.start_line AS start_line, m.end_line AS end_line, "
            "       m.return_type AS return_type",
            {"id": method_id},
        )
        if not rows:
            return None
        return self._row_to_entity(rows[0], LABEL_METHOD)

    # ------------------------------------------------------------------
    # File-level queries
    # ------------------------------------------------------------------

    def get_file_definitions(self, file_id: str) -> List[GraphEntity]:
        """Return all Class, Function and Method nodes defined in *file_id*.

        Traverses ``(:File)-[:DEFINES]->()`` edges.
        """
        rows = self._client.execute_read(
            f"MATCH (f:{LABEL_FILE} {{id: $file_id}})-[:{REL_DEFINES}]->(e) "
            "RETURN e.id AS id, labels(e)[0] AS label, "
            "       e.name AS name, e.file_path AS file_path, "
            "       e.start_line AS start_line, e.end_line AS end_line, "
            "       e.return_type AS return_type, e.parent_class AS parent_class, "
            "       e.language AS language",
            {"file_id": file_id},
        )
        return [self._row_to_entity(r, r["label"]) for r in rows]

    def get_files_in_repository(self, repository_id: str) -> List[GraphEntity]:
        """Return all File nodes belonging to *repository_id*."""
        rows = self._client.execute_read(
            f"MATCH (r:{LABEL_REPOSITORY} {{id: $repo_id}})-[:{REL_CONTAINS}]->(f:{LABEL_FILE}) "
            "RETURN f.id AS id, f.file_path AS file_path, f.language AS language",
            {"repo_id": repository_id},
        )
        return [
            GraphEntity(
                id=r["id"],
                label=LABEL_FILE,
                properties={"file_path": r.get("file_path"), "language": r.get("language")},
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Class-level queries
    # ------------------------------------------------------------------

    def get_class_methods(self, class_id: str) -> List[GraphEntity]:
        """Return all Method nodes contained by the Class *class_id*.

        Traverses ``(:Class)-[:CONTAINS]->(:Method)`` edges.
        """
        rows = self._client.execute_read(
            f"MATCH (c:{LABEL_CLASS} {{id: $class_id}})-[:{REL_CONTAINS}]->(m:{LABEL_METHOD}) "
            "RETURN m.id AS id, m.name AS name, m.file_path AS file_path, "
            "       m.parent_class AS parent_class, "
            "       m.start_line AS start_line, m.end_line AS end_line, "
            "       m.return_type AS return_type",
            {"class_id": class_id},
        )
        return [self._row_to_entity(r, LABEL_METHOD) for r in rows]

    def get_class_parents(self, class_id: str) -> List[GraphEntity]:
        """Return direct parent Class nodes via ``(:Class)-[:INHERITS]->(:Class)``."""
        rows = self._client.execute_read(
            f"MATCH (c:{LABEL_CLASS} {{id: $class_id}})-[:{REL_INHERITS}]->(p:{LABEL_CLASS}) "
            "RETURN p.id AS id, p.name AS name, p.file_path AS file_path, "
            "       p.start_line AS start_line, p.end_line AS end_line",
            {"class_id": class_id},
        )
        return [self._row_to_entity(r, LABEL_CLASS) for r in rows]

    def get_class_children(self, class_id: str) -> List[GraphEntity]:
        """Return direct child Class nodes via ``(:Class)-[:INHERITS]->(:Class)``."""
        rows = self._client.execute_read(
            f"MATCH (c:{LABEL_CLASS})-[:{REL_INHERITS}]->(p:{LABEL_CLASS} {{id: $class_id}}) "
            "RETURN c.id AS id, c.name AS name, c.file_path AS file_path, "
            "       c.start_line AS start_line, c.end_line AS end_line",
            {"class_id": class_id},
        )
        return [self._row_to_entity(r, LABEL_CLASS) for r in rows]

    # ------------------------------------------------------------------
    # Call-graph queries
    # ------------------------------------------------------------------

    def get_callers(self, entity_id: str) -> List[GraphEntity]:
        """Return all entities that directly call the entity with *entity_id*.

        Traverses incoming ``[:CALLS]`` edges.
        """
        rows = self._client.execute_read(
            "MATCH (caller)-[:" + REL_CALLS + "]->(callee) "
            "WHERE callee.id = $entity_id "
            "  AND (caller:" + LABEL_FUNCTION + " OR caller:" + LABEL_METHOD + ") "
            "RETURN caller.id AS id, labels(caller)[0] AS label, "
            "       caller.name AS name, caller.file_path AS file_path, "
            "       caller.start_line AS start_line, caller.end_line AS end_line, "
            "       caller.return_type AS return_type, "
            "       caller.parent_class AS parent_class",
            {"entity_id": entity_id},
        )
        return [self._row_to_entity(r, r["label"]) for r in rows]

    def get_callees(self, entity_id: str) -> List[GraphEntity]:
        """Return all entities directly called by the entity with *entity_id*.

        Traverses outgoing ``[:CALLS]`` edges.
        """
        rows = self._client.execute_read(
            "MATCH (caller)-[:" + REL_CALLS + "]->(callee) "
            "WHERE caller.id = $entity_id "
            "  AND (callee:" + LABEL_FUNCTION + " OR callee:" + LABEL_METHOD + ") "
            "RETURN callee.id AS id, labels(callee)[0] AS label, "
            "       callee.name AS name, callee.file_path AS file_path, "
            "       callee.start_line AS start_line, callee.end_line AS end_line, "
            "       callee.return_type AS return_type, "
            "       callee.parent_class AS parent_class",
            {"entity_id": entity_id},
        )
        return [self._row_to_entity(r, r["label"]) for r in rows]

    def get_dependencies(self, entity_id: str) -> List[GraphEntity]:
        """Return all entities this entity transitively depends on.

        Follows outgoing CALLS edges up to 5 hops (practical limit for
        static analysis; avoids runaway traversal on large graphs).
        """
        rows = self._client.execute_read(
            "MATCH (start)-[:" + REL_CALLS + "*1..5]->(dep) "
            "WHERE start.id = $entity_id "
            "  AND dep.id <> $entity_id "
            "  AND (dep:" + LABEL_FUNCTION + " OR dep:" + LABEL_METHOD + ") "
            "RETURN DISTINCT dep.id AS id, labels(dep)[0] AS label, "
            "       dep.name AS name, dep.file_path AS file_path, "
            "       dep.start_line AS start_line, dep.end_line AS end_line, "
            "       dep.return_type AS return_type, "
            "       dep.parent_class AS parent_class",
            {"entity_id": entity_id},
        )
        return [self._row_to_entity(r, r["label"]) for r in rows]

    def get_dependents(self, entity_id: str) -> List[GraphEntity]:
        """Return all entities that transitively depend on this entity.

        Follows incoming CALLS edges up to 5 hops.
        """
        rows = self._client.execute_read(
            "MATCH (dep)-[:" + REL_CALLS + "*1..5]->(target) "
            "WHERE target.id = $entity_id "
            "  AND dep.id <> $entity_id "
            "  AND (dep:" + LABEL_FUNCTION + " OR dep:" + LABEL_METHOD + ") "
            "RETURN DISTINCT dep.id AS id, labels(dep)[0] AS label, "
            "       dep.name AS name, dep.file_path AS file_path, "
            "       dep.start_line AS start_line, dep.end_line AS end_line, "
            "       dep.return_type AS return_type, "
            "       dep.parent_class AS parent_class",
            {"entity_id": entity_id},
        )
        return [self._row_to_entity(r, r["label"]) for r in rows]

    # ------------------------------------------------------------------
    # Context-gathering queries
    # ------------------------------------------------------------------

    def get_entity_context(
        self, entity_id: str, depth: int = 1
    ) -> Dict[str, Any]:
        """Return a dict of related entities within *depth* hops.

        Collects callers, callees, and (for classes) methods and parents
        in a single pass.  Returns a plain ``dict`` for lightweight use
        cases; use :meth:`get_code_context` for the typed ``CodeContext``.
        """
        ctx: Dict[str, Any] = {
            "entity_id": entity_id,
            "callers": [e.properties | {"id": e.id, "label": e.label}
                        for e in self.get_callers(entity_id)],
            "callees": [e.properties | {"id": e.id, "label": e.label}
                        for e in self.get_callees(entity_id)],
        }
        if depth >= 1:
            ctx["class_methods"] = [
                e.properties | {"id": e.id, "label": e.label}
                for e in self.get_class_methods(entity_id)
            ]
            ctx["class_parents"] = [
                e.properties | {"id": e.id, "label": e.label}
                for e in self.get_class_parents(entity_id)
            ]
            ctx["class_children"] = [
                e.properties | {"id": e.id, "label": e.label}
                for e in self.get_class_children(entity_id)
            ]
        return ctx

    def get_related_code(
        self, entity_id: str, depth: int = 1
    ) -> List[GraphEntity]:
        """Return all code entities reachable within *depth* CALLS hops.

        Combines both callers and callees within the given depth.
        """
        depth = max(1, min(depth, 5))  # clamp to [1, 5]
        rows = self._client.execute_read(
            "MATCH (start)-[:" + REL_CALLS + "*1.." + str(depth) + "]-(related) "
            "WHERE start.id = $entity_id "
            "  AND related.id <> $entity_id "
            "  AND (related:" + LABEL_FUNCTION + " OR related:" + LABEL_METHOD + ") "
            "RETURN DISTINCT related.id AS id, labels(related)[0] AS label, "
            "       related.name AS name, related.file_path AS file_path, "
            "       related.start_line AS start_line, related.end_line AS end_line, "
            "       related.return_type AS return_type, "
            "       related.parent_class AS parent_class",
            {"entity_id": entity_id},
        )
        return [self._row_to_entity(r, r["label"]) for r in rows]

    def get_code_context(
        self, entity_id: str, max_depth: int = 2
    ) -> CodeContext:
        """Build a complete :class:`CodeContext` for *entity_id*.

        Collects: the entity itself (trying each label in turn), its file,
        its parent class (if it is a Method), its class methods (if a Class),
        inheritance parents and children (if a Class), callers, callees, and
        related entities within *max_depth* CALLS hops.

        Only information that actually exists in the graph is included.
        Missing nodes simply leave the corresponding field as ``None`` or
        empty list.
        """
        ctx = CodeContext()

        # Resolve entity — try each code label
        entity = (
            self.get_method(entity_id)
            or self.get_function(entity_id)
            or self.get_class(entity_id)
            or self.get_file(entity_id)
            or self.get_repository(entity_id)
        )
        ctx.entity = entity

        if entity is None:
            return ctx

        label = entity.label

        # File that defines this entity
        if label in (LABEL_CLASS, LABEL_FUNCTION, LABEL_METHOD):
            ctx.file = self._get_defining_file(entity_id)

        # Parent class (for methods)
        if label == LABEL_METHOD:
            ctx.parent_class = self._get_containing_class(entity_id)

        # Methods (for classes)
        if label == LABEL_CLASS:
            ctx.methods = self.get_class_methods(entity_id)
            ctx.parents = self.get_class_parents(entity_id)
            ctx.children = self.get_class_children(entity_id)

        # Call-graph
        if label in (LABEL_FUNCTION, LABEL_METHOD):
            ctx.callers = self.get_callers(entity_id)
            ctx.callees = self.get_callees(entity_id)
            ctx.related_entities = self.get_related_code(entity_id, depth=max_depth)

        return ctx

    # ------------------------------------------------------------------
    # Name-based search helpers (for RAG / future LLM use)
    # ------------------------------------------------------------------

    def find_entity_by_name(self, name: str) -> Optional[GraphEntity]:
        """Return the first entity whose ``name`` property matches *name*.

        Searches Class, Function, and Method nodes in that order.
        Returns ``None`` when nothing is found.  Use
        :meth:`find_entities_by_name` to get all matches.
        """
        results = self.find_entities_by_name(name)
        return results[0] if results else None

    def find_entities_by_name(self, name: str) -> List[GraphEntity]:
        """Return all Class, Function, and Method nodes named *name*."""
        rows = self._client.execute_read(
            "MATCH (e) "
            "WHERE e.name = $name "
            "  AND (e:" + LABEL_CLASS + " OR e:" + LABEL_FUNCTION + " OR e:" + LABEL_METHOD + ") "
            "RETURN e.id AS id, labels(e)[0] AS label, "
            "       e.name AS name, e.file_path AS file_path, "
            "       e.start_line AS start_line, e.end_line AS end_line, "
            "       e.return_type AS return_type, e.parent_class AS parent_class",
            {"name": name},
        )
        return [self._row_to_entity(r, r["label"]) for r in rows]

    def find_entities_in_file(self, file_id: str) -> List[GraphEntity]:
        """Return all entities (Class, Function, Method) defined in *file_id*.

        Alias for :meth:`get_file_definitions` — the more readable name
        for use in higher-level query helpers.
        """
        return self.get_file_definitions(file_id)

    def search_code_entities(self, query: str) -> List[GraphEntity]:
        """Case-insensitive substring search over entity names.

        Searches Class, Function, and Method nodes for any whose ``name``
        contains *query* (case-insensitive).  Uses ``toLower`` in Cypher
        so no full-text index is required.

        Parameters
        ----------
        query:
            Substring to search for (e.g. ``"calc"`` matches ``"calculate"``).
        """
        rows = self._client.execute_read(
            "MATCH (e) "
            "WHERE (e:" + LABEL_CLASS + " OR e:" + LABEL_FUNCTION + " OR e:" + LABEL_METHOD + ") "
            "  AND toLower(e.name) CONTAINS toLower($query) "
            "RETURN e.id AS id, labels(e)[0] AS label, "
            "       e.name AS name, e.file_path AS file_path, "
            "       e.start_line AS start_line, e.end_line AS end_line, "
            "       e.return_type AS return_type, e.parent_class AS parent_class "
            "ORDER BY e.name",
            {"query": query},
        )
        return [self._row_to_entity(r, r["label"]) for r in rows]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_defining_file(self, entity_id: str) -> Optional[GraphEntity]:
        """Return the File node that DEFINES the entity with *entity_id*."""
        rows = self._client.execute_read(
            f"MATCH (f:{LABEL_FILE})-[:{REL_DEFINES}]->(e) "
            "WHERE e.id = $entity_id "
            "RETURN f.id AS id, f.file_path AS file_path, f.language AS language",
            {"entity_id": entity_id},
        )
        if not rows:
            return None
        r = rows[0]
        return GraphEntity(
            id=r["id"],
            label=LABEL_FILE,
            properties={"file_path": r.get("file_path"), "language": r.get("language")},
        )

    def _get_containing_class(self, method_id: str) -> Optional[GraphEntity]:
        """Return the Class node that CONTAINS the method *method_id*."""
        rows = self._client.execute_read(
            f"MATCH (c:{LABEL_CLASS})-[:{REL_CONTAINS}]->(m:{LABEL_METHOD} {{id: $method_id}}) "
            "RETURN c.id AS id, c.name AS name, c.file_path AS file_path, "
            "       c.start_line AS start_line, c.end_line AS end_line",
            {"method_id": method_id},
        )
        if not rows:
            return None
        return self._row_to_entity(rows[0], LABEL_CLASS)

    @staticmethod
    def _row_to_entity(row: Dict[str, Any], label: str) -> GraphEntity:
        """Convert a Cypher result row to a :class:`GraphEntity`."""
        entity_id = row.get("id", "")
        # Collect all properties except 'id' and 'label' (they go on the entity)
        props = {
            k: v for k, v in row.items()
            if k not in ("id", "label") and v is not None
        }
        return GraphEntity(id=entity_id, label=label, properties=props)
