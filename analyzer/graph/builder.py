"""
Graph builder.

Translates resolved :class:`~analyzer.models.code_intelligence.RepositoryFile`
objects into Neo4j nodes and relationships using the schema defined in
:mod:`analyzer.graph.schema`.

All Cypher is parameterised and uses ``MERGE`` so the builder is fully
idempotent: running it twice on the same data produces the same graph.

Separation of concerns
-----------------------
* Parsing / extraction  → ``analyzer.extraction``
* Symbol resolution     → ``analyzer.resolution``
* Graph persistence     → **this module**

The builder receives *already-resolved* ``RepositoryFile`` objects.  It
does not call the parser or resolver itself, except through the high-level
:func:`build_repository_graph` convenience function.
"""

from __future__ import annotations

import hashlib
import logging
import os
from dataclasses import dataclass, field
from typing import List, Optional

from analyzer.graph.neo4j_client import Neo4jClient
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
from analyzer.models.code_intelligence import (
    CodeClass,
    CodeFunction,
    EntityType,
    RepositoryFile,
    ResolutionStatus,
)
from analyzer.resolution.resolver import resolve_repository

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------


@dataclass
class GraphStats:
    """Counts returned by :func:`build_repository_graph`.

    All counters reflect the number of nodes/relationships written (or
    updated via MERGE) during the current build run.
    """

    files_processed: int = 0
    classes: int = 0
    functions: int = 0
    methods: int = 0
    calls_resolved: int = 0
    calls_unresolved: int = 0
    inheritance_relationships: int = 0


# ---------------------------------------------------------------------------
# GraphBuilder
# ---------------------------------------------------------------------------


class GraphBuilder:
    """Writes resolved CIM data into Neo4j.

    Parameters
    ----------
    client:
        A connected :class:`~analyzer.graph.neo4j_client.Neo4jClient`.
    """

    def __init__(self, client: Neo4jClient) -> None:
        self._client = client

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def build(
        self,
        repository_id: str,
        repository_name: str,
        resolved_files: List[RepositoryFile],
    ) -> GraphStats:
        """Persist *resolved_files* into the graph.

        Parameters
        ----------
        repository_id:
            Stable identifier for the repository (e.g. SHA-256 of the
            root path, as produced by ``scan_repository``).
        repository_name:
            Human-readable name (basename of the root directory).
        resolved_files:
            Output of :func:`~analyzer.resolution.resolver.resolve_repository`.
            Calls inside these files must already have their
            ``resolution_status``, ``target_id``, and ``target_name``
            fields populated.

        Returns
        -------
        GraphStats
            Counters for the entities written.
        """
        stats = GraphStats()

        # 1. Repository node
        self._merge_repository(repository_id, repository_name)

        # 2. File nodes + all their contained entities
        for rf in resolved_files:
            self._merge_file(repository_id, rf)
            self._merge_classes(rf, stats)
            self._merge_functions(rf, stats)
            stats.files_processed += 1

        # 3. CALLS relationships (cross-file, so done after all nodes exist)
        for rf in resolved_files:
            self._create_calls(rf, stats)

        # 4. INHERITS relationships
        for rf in resolved_files:
            self._create_inherits(rf, stats)

        logger.info(
            "Graph build complete: %s",
            stats,
        )
        return stats

    # ------------------------------------------------------------------
    # Repository
    # ------------------------------------------------------------------

    def _merge_repository(self, repo_id: str, repo_name: str) -> None:
        query = (
            f"MERGE (r:{LABEL_REPOSITORY} {{id: $id}}) "
            "SET r.name = $name"
        )
        self._client.execute_query(query, {"id": repo_id, "name": repo_name})

    # ------------------------------------------------------------------
    # File
    # ------------------------------------------------------------------

    def _merge_file(self, repo_id: str, rf: RepositoryFile) -> None:
        query = (
            f"MERGE (f:{LABEL_FILE} {{id: $id}}) "
            "SET f.file_path = $file_path, "
            "    f.language  = $language "
            f"WITH f "
            f"MATCH (r:{LABEL_REPOSITORY} {{id: $repo_id}}) "
            f"MERGE (r)-[:{REL_CONTAINS}]->(f)"
        )
        self._client.execute_query(query, {
            "id": rf.id,
            "file_path": rf.file_path,
            "language": rf.language,
            "repo_id": repo_id,
        })

    # ------------------------------------------------------------------
    # Classes
    # ------------------------------------------------------------------

    def _merge_classes(self, rf: RepositoryFile, stats: GraphStats) -> None:
        for cls in rf.classes:
            self._merge_class_node(rf.id, cls)
            stats.classes += 1
            for method in cls.methods:
                self._merge_method_node(rf.id, cls.name, method)
                stats.methods += 1

    def _merge_class_node(self, file_id: str, cls: CodeClass) -> None:
        query = (
            f"MERGE (c:{LABEL_CLASS} {{id: $id}}) "
            "SET c.name       = $name, "
            "    c.file_path  = $file_path, "
            "    c.start_line = $start_line, "
            "    c.end_line   = $end_line "
            f"WITH c "
            f"MATCH (f:{LABEL_FILE} {{id: $file_id}}) "
            f"MERGE (f)-[:{REL_DEFINES}]->(c)"
        )
        self._client.execute_query(query, {
            "id": cls.id,
            "name": cls.name,
            "file_path": cls.file_path,
            "start_line": cls.location.start_line,
            "end_line": cls.location.end_line,
            "file_id": file_id,
        })

    def _merge_method_node(
        self, file_id: str, class_name: str, method: CodeFunction
    ) -> None:
        # MERGE the Method node and wire it to both File and Class
        query = (
            f"MERGE (m:{LABEL_METHOD} {{id: $id}}) "
            "SET m.name         = $name, "
            "    m.file_path    = $file_path, "
            "    m.parent_class = $parent_class, "
            "    m.start_line   = $start_line, "
            "    m.end_line     = $end_line, "
            "    m.return_type  = $return_type "
            f"WITH m "
            f"MATCH (f:{LABEL_FILE} {{id: $file_id}}) "
            f"MERGE (f)-[:{REL_DEFINES}]->(m) "
            f"WITH m "
            f"MATCH (c:{LABEL_CLASS} {{id: $class_id}}) "
            f"MERGE (c)-[:{REL_CONTAINS}]->(m)"
        )
        self._client.execute_query(query, {
            "id": method.id,
            "name": method.name,
            "file_path": method.file_path,
            "parent_class": class_name,
            "start_line": method.location.start_line,
            "end_line": method.location.end_line,
            "return_type": method.return_type,
            "file_id": file_id,
            "class_id": _make_id(method.file_path, class_name),
        })

    # ------------------------------------------------------------------
    # Module-level functions
    # ------------------------------------------------------------------

    def _merge_functions(self, rf: RepositoryFile, stats: GraphStats) -> None:
        for fn in rf.functions:
            self._merge_function_node(rf.id, fn)
            stats.functions += 1

    def _merge_function_node(self, file_id: str, fn: CodeFunction) -> None:
        query = (
            f"MERGE (f:{LABEL_FUNCTION} {{id: $id}}) "
            "SET f.name        = $name, "
            "    f.file_path   = $file_path, "
            "    f.start_line  = $start_line, "
            "    f.end_line    = $end_line, "
            "    f.return_type = $return_type "
            f"WITH f "
            f"MATCH (file:{LABEL_FILE} {{id: $file_id}}) "
            f"MERGE (file)-[:{REL_DEFINES}]->(f)"
        )
        self._client.execute_query(query, {
            "id": fn.id,
            "name": fn.name,
            "file_path": fn.file_path,
            "start_line": fn.location.start_line,
            "end_line": fn.location.end_line,
            "return_type": fn.return_type,
            "file_id": file_id,
        })

    # ------------------------------------------------------------------
    # CALLS relationships
    # ------------------------------------------------------------------

    def _create_calls(self, rf: RepositoryFile, stats: GraphStats) -> None:
        for cls in rf.classes:
            for method in cls.methods:
                for call in method.calls:
                    if call.resolution_status == ResolutionStatus.RESOLVED:
                        self._merge_calls_rel(method.id, call.target_id)
                        stats.calls_resolved += 1
                    else:
                        stats.calls_unresolved += 1

        for fn in rf.functions:
            for call in fn.calls:
                if call.resolution_status == ResolutionStatus.RESOLVED:
                    self._merge_calls_rel(fn.id, call.target_id)
                    stats.calls_resolved += 1
                else:
                    stats.calls_unresolved += 1

    def _merge_calls_rel(self, caller_id: str, callee_id: str) -> None:
        """Create a CALLS edge between two code entities.

        Both the caller and callee may be Function or Method nodes.
        The query uses ``MATCH`` on any combination, then ``MERGE``
        the relationship to keep it idempotent.
        """
        query = (
            f"MATCH (caller) "
            f"WHERE caller.id = $caller_id "
            f"  AND (caller:{LABEL_FUNCTION} OR caller:{LABEL_METHOD}) "
            f"MATCH (callee) "
            f"WHERE callee.id = $callee_id "
            f"  AND (callee:{LABEL_FUNCTION} OR callee:{LABEL_METHOD}) "
            f"MERGE (caller)-[:{REL_CALLS}]->(callee)"
        )
        self._client.execute_query(query, {
            "caller_id": caller_id,
            "callee_id": callee_id,
        })

    # ------------------------------------------------------------------
    # INHERITS relationships
    # ------------------------------------------------------------------

    def _create_inherits(self, rf: RepositoryFile, stats: GraphStats) -> None:
        for cls in rf.classes:
            for parent_name in cls.parent_classes:
                # Try to find the parent Class node by name.
                # If the parent is not indexed (e.g. JDK type), skip silently.
                created = self._merge_inherits_rel(cls.id, parent_name)
                if created:
                    stats.inheritance_relationships += 1

    def _merge_inherits_rel(self, child_id: str, parent_name: str) -> bool:
        """Attempt to create INHERITS edge.  Returns True if parent exists."""
        query = (
            f"MATCH (child:{LABEL_CLASS} {{id: $child_id}}) "
            f"MATCH (parent:{LABEL_CLASS} {{name: $parent_name}}) "
            f"MERGE (child)-[:{REL_INHERITS}]->(parent) "
            "RETURN count(*) AS created"
        )
        results = self._client.execute_query(query, {
            "child_id": child_id,
            "parent_name": parent_name,
        })
        return bool(results and results[0].get("created", 0) > 0)


# ---------------------------------------------------------------------------
# Convenience factory — one-shot public entry point
# ---------------------------------------------------------------------------


def build_repository_graph(
    repository_files: List[RepositoryFile],
    repository_name: str,
    client: Neo4jClient,
    repository_id: Optional[str] = None,
) -> GraphStats:
    """Resolve calls and persist the entire repository graph.

    This is the main entry point for downstream code.  It:

    1. Runs :func:`~analyzer.resolution.resolver.resolve_repository` on
       *repository_files* to populate ``Call.target_id`` etc.
    2. Builds a stable ``repository_id`` if one is not supplied.
    3. Passes the resolved files to :class:`GraphBuilder`.
    4. Returns :class:`GraphStats`.

    Parameters
    ----------
    repository_files:
        Raw ``RepositoryFile`` objects from the extraction pipeline
        (calls do not need to be pre-resolved).
    repository_name:
        Human-readable repository name (e.g. the root directory basename).
    client:
        A connected :class:`Neo4jClient`.
    repository_id:
        Optional stable ID.  When omitted, a SHA-256 of *repository_name*
        is used so the same name always yields the same ID.

    Returns
    -------
    GraphStats
        Counters for every entity written.
    """
    if repository_id is None:
        repository_id = hashlib.sha256(repository_name.encode()).hexdigest()

    # Resolve calls across all files
    resolved_files = resolve_repository(repository_files)

    builder = GraphBuilder(client)
    return builder.build(
        repository_id=repository_id,
        repository_name=repository_name,
        resolved_files=resolved_files,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _make_id(file_path: str, qualified_name: str) -> str:
    """Reproduce the same ID formula used by the extractors."""
    raw = f"{file_path}::{qualified_name}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]
