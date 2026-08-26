"""
LegacyLens graph schema definition.

Graph model
-----------

Nodes
~~~~~
``(:Repository {id, name})``
    One node per scanned repository.

``(:File {id, file_path, language})``
    One node per source file in the repository.

``(:Class {id, name, file_path, start_line, end_line})``
    One node per class definition.

``(:Function {id, name, file_path, start_line, end_line, return_type})``
    One node per module-level (top-level) function.

``(:Method {id, name, file_path, parent_class, start_line, end_line, return_type})``
    One node per method (function inside a class).

Relationships
~~~~~~~~~~~~~
``(:Repository)-[:CONTAINS]->(:File)``
``(:File)-[:DEFINES]->(:Class)``
``(:File)-[:DEFINES]->(:Function)``
``(:File)-[:DEFINES]->(:Method)``
``(:Class)-[:CONTAINS]->(:Method)``
``(:Function)-[:CALLS]->(:Function|:Method)``
``(:Method)-[:CALLS]->(:Function|:Method)``
``(:Class)-[:INHERITS]->(:Class)``

Only resolved calls (``resolution_status == "resolved"``) produce a
``CALLS`` edge.  Unresolved and ambiguous calls are silently skipped.

Constraints / indexes
~~~~~~~~~~~~~~~~~~~~~
Each node label has a uniqueness constraint on its ``id`` property so
that ``MERGE`` on ``id`` is safe and fast.
"""

from __future__ import annotations

import logging
from typing import List

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Node labels
# ---------------------------------------------------------------------------

LABEL_REPOSITORY = "Repository"
LABEL_FILE = "File"
LABEL_CLASS = "Class"
LABEL_FUNCTION = "Function"
LABEL_METHOD = "Method"

# ---------------------------------------------------------------------------
# Relationship types
# ---------------------------------------------------------------------------

REL_CONTAINS = "CONTAINS"
REL_DEFINES = "DEFINES"
REL_CALLS = "CALLS"
REL_INHERITS = "INHERITS"

# ---------------------------------------------------------------------------
# Constraint / index DDL
# ---------------------------------------------------------------------------

#: Cypher statements that establish uniqueness constraints on ``id``.
#: Safe to run repeatedly — Neo4j 5 uses ``CREATE CONSTRAINT IF NOT EXISTS``.
CONSTRAINT_STATEMENTS: List[str] = [
    # Repository
    "CREATE CONSTRAINT repository_id_unique IF NOT EXISTS "
    "FOR (n:Repository) REQUIRE n.id IS UNIQUE",

    # File
    "CREATE CONSTRAINT file_id_unique IF NOT EXISTS "
    "FOR (n:File) REQUIRE n.id IS UNIQUE",

    # Class
    "CREATE CONSTRAINT class_id_unique IF NOT EXISTS "
    "FOR (n:Class) REQUIRE n.id IS UNIQUE",

    # Function
    "CREATE CONSTRAINT function_id_unique IF NOT EXISTS "
    "FOR (n:Function) REQUIRE n.id IS UNIQUE",

    # Method
    "CREATE CONSTRAINT method_id_unique IF NOT EXISTS "
    "FOR (n:Method) REQUIRE n.id IS UNIQUE",
]

#: Additional lookup indexes.
INDEX_STATEMENTS: List[str] = [
    # Fast lookup by name for all code entities
    "CREATE INDEX class_name_index IF NOT EXISTS "
    "FOR (n:Class) ON (n.name)",

    "CREATE INDEX function_name_index IF NOT EXISTS "
    "FOR (n:Function) ON (n.name)",

    "CREATE INDEX method_name_index IF NOT EXISTS "
    "FOR (n:Method) ON (n.name)",

    # Fast lookup of all nodes in a file
    "CREATE INDEX file_path_index IF NOT EXISTS "
    "FOR (n:File) ON (n.file_path)",
]


class GraphSchema:
    """Helper that applies the schema (constraints + indexes) to Neo4j.

    Parameters
    ----------
    client:
        A connected :class:`~analyzer.graph.neo4j_client.Neo4jClient`.
    """

    def __init__(self, client) -> None:  # type: ignore[annotation]
        self._client = client

    def apply(self) -> None:
        """Create all constraints and indexes (idempotent).

        Safe to call on a database that already has the schema applied.
        """
        for stmt in CONSTRAINT_STATEMENTS:
            try:
                self._client.execute_query(stmt)
                logger.debug("Applied: %s", stmt[:60])
            except Exception as exc:  # pragma: no cover
                logger.warning("Schema statement failed (may already exist): %s", exc)

        for stmt in INDEX_STATEMENTS:
            try:
                self._client.execute_query(stmt)
                logger.debug("Applied: %s", stmt[:60])
            except Exception as exc:  # pragma: no cover
                logger.warning("Index statement failed (may already exist): %s", exc)

        logger.info("LegacyLens graph schema applied.")
