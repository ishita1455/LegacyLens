"""
Neo4j graph storage for the LegacyLens code-intelligence pipeline.

Public API
----------
Neo4jClient          — connection wrapper (neo4j_client.py)
GraphSchema          — constraint/index helpers  (schema.py)
GraphBuilder         — CIM → graph node/edge writer (builder.py)
build_repository_graph — one-shot high-level entry point (builder.py)
GraphStats           — statistics dataclass returned by the builder
"""

from analyzer.graph.builder import GraphBuilder, GraphStats, build_repository_graph
from analyzer.graph.neo4j_client import Neo4jClient
from analyzer.graph.schema import GraphSchema

__all__ = [
    "Neo4jClient",
    "GraphSchema",
    "GraphBuilder",
    "GraphStats",
    "build_repository_graph",
]
