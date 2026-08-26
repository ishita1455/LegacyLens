"""
Neo4j connection wrapper.

Reads all connection settings from environment variables so that no
credentials ever appear in source code.

Environment variables
---------------------
NEO4J_URI       Bolt URI, e.g. ``bolt://localhost:7687``
NEO4J_USERNAME  Database user, e.g. ``neo4j``
NEO4J_PASSWORD  Database password
NEO4J_DATABASE  Logical database name (default: ``neo4j``)

Usage::

    client = Neo4jClient.from_env()
    with client:
        results = client.execute_query("RETURN 1 AS n")

Or explicitly::

    client = Neo4jClient(uri="bolt://localhost:7687",
                         username="neo4j",
                         password="secret")
    client.connect()
    ...
    client.close()
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

from neo4j import GraphDatabase, ManagedTransaction

logger = logging.getLogger(__name__)


class Neo4jClient:
    """Thin wrapper around the official Neo4j Python driver.

    Parameters
    ----------
    uri:
        Bolt URI of the Neo4j instance.
    username:
        Database user.
    password:
        Database password.
    database:
        Logical database to use.  Defaults to ``"neo4j"``.
    """

    def __init__(
        self,
        uri: str,
        username: str,
        password: str,
        database: str = "neo4j",
    ) -> None:
        self._uri = uri
        self._username = username
        self._password = password
        self._database = database
        self._driver = None

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_env(cls) -> "Neo4jClient":
        """Construct a client from environment variables.

        Raises
        ------
        EnvironmentError
            When any required variable (``NEO4J_URI``, ``NEO4J_USERNAME``,
            ``NEO4J_PASSWORD``) is missing.
        """
        uri = os.environ.get("NEO4J_URI", "")
        username = os.environ.get("NEO4J_USERNAME", "")
        password = os.environ.get("NEO4J_PASSWORD", "")
        database = os.environ.get("NEO4J_DATABASE", "neo4j")

        missing = [v for v, val in (
            ("NEO4J_URI", uri),
            ("NEO4J_USERNAME", username),
            ("NEO4J_PASSWORD", password),
        ) if not val]

        if missing:
            raise EnvironmentError(
                f"Missing required environment variables: {', '.join(missing)}"
            )

        return cls(uri=uri, username=username, password=password, database=database)

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------

    def connect(self) -> None:
        """Open the driver connection to Neo4j."""
        if self._driver is not None:
            return
        self._driver = GraphDatabase.driver(
            self._uri,
            auth=(self._username, self._password),
        )
        logger.debug("Neo4j driver opened: %s (db=%s)", self._uri, self._database)

    def close(self) -> None:
        """Close the driver and release all resources."""
        if self._driver is not None:
            self._driver.close()
            self._driver = None
            logger.debug("Neo4j driver closed.")

    def verify_connectivity(self) -> None:
        """Raise if the server is not reachable.

        Calls ``driver.verify_connectivity()`` which performs a lightweight
        handshake without executing any Cypher.
        """
        self._ensure_connected()
        self._driver.verify_connectivity()

    # ------------------------------------------------------------------
    # Context-manager support
    # ------------------------------------------------------------------

    def __enter__(self) -> "Neo4jClient":
        self.connect()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Query execution
    # ------------------------------------------------------------------

    def execute_query(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Run *query* in a managed transaction and return all records.

        Parameters
        ----------
        query:
            Parameterised Cypher query string.
        parameters:
            Mapping of parameter names to values.  May be ``None``.

        Returns
        -------
        List[Dict[str, Any]]
            Each element is a dict mapping result column names to values.
        """
        self._ensure_connected()
        params = parameters or {}

        def _run(tx: ManagedTransaction) -> List[Dict[str, Any]]:
            result = tx.run(query, **params)
            return [record.data() for record in result]

        with self._driver.session(database=self._database) as session:
            return session.execute_write(_run)

    def execute_read(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Run *query* in a read transaction and return all records."""
        self._ensure_connected()
        params = parameters or {}

        def _run(tx: ManagedTransaction) -> List[Dict[str, Any]]:
            result = tx.run(query, **params)
            return [record.data() for record in result]

        with self._driver.session(database=self._database) as session:
            return session.execute_read(_run)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_connected(self) -> None:
        if self._driver is None:
            self.connect()

    @property
    def database(self) -> str:
        """The logical database this client targets."""
        return self._database
