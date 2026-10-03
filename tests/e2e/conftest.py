"""
tests/e2e/conftest.py
=====================
Shared Skip_Guard helpers, pytest.mark.skipif markers, path constants,
and fixtures used by all E2E test modules.

Every test in the E2E suite that requires an external service imports its
Skip_Guard from here so the reason strings are defined in exactly one place.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Generator

import pytest

# ---------------------------------------------------------------------------
# Path constants
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SAMPLE_REPO = REPO_ROOT / "tests" / "fixtures" / "sample_repo"
SAMPLE_REPO_STR = str(SAMPLE_REPO)

# Files confirmed present in the fixture
FIXTURE_PY_FILES = ["main.py", "utils.py", "models.py", "services.py"]

# ---------------------------------------------------------------------------
# Availability-check functions (each returns bool)
# ---------------------------------------------------------------------------


def _backend_available() -> bool:
    """Return True when the FastAPI backend is reachable on port 8000."""
    try:
        import requests  # type: ignore[import]
        r = requests.get("http://localhost:8000/health", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def _neo4j_available() -> bool:
    """Return True when Neo4j accepts a Bolt connection."""
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    user = os.environ.get("NEO4J_USERNAME", "neo4j")
    pwd = os.environ.get("NEO4J_PASSWORD", "")
    try:
        from analyzer.graph.neo4j_client import Neo4jClient
        c = Neo4jClient(uri=uri, username=user, password=pwd)
        c.connect()
        c.verify_connectivity()
        c.close()
        return True
    except Exception:
        return False


def _qdrant_available() -> bool:
    """Return True when Qdrant health endpoint responds."""
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    try:
        from analyzer.vectorstore.qdrant_store import QdrantStore, QdrantConfig
        return QdrantStore(QdrantConfig(url=url, vector_size=3)).health_check()
    except Exception:
        return False


def _embedding_configured() -> bool:
    """Return True when EMBEDDING_API_KEY is set and non-empty."""
    return bool(os.environ.get("EMBEDDING_API_KEY", "").strip())


def _openrouter_configured() -> bool:
    """Return True when OPENROUTER_API_KEY is set and non-empty."""
    return bool(os.environ.get("OPENROUTER_API_KEY", "").strip())


def _docker_available() -> bool:
    """Return True when the Docker daemon responds to 'docker info'."""
    try:
        r = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            timeout=10,
        )
        return r.returncode == 0
    except Exception:
        return False


# ---------------------------------------------------------------------------
# pytest.mark.skipif markers
# ---------------------------------------------------------------------------

backend_available = pytest.mark.skipif(
    not _backend_available(),
    reason="Backend not reachable",
)

neo4j_available = pytest.mark.skipif(
    not _neo4j_available(),
    reason="Neo4j not reachable",
)

qdrant_available = pytest.mark.skipif(
    not _qdrant_available(),
    reason="Qdrant not reachable",
)

embedding_configured = pytest.mark.skipif(
    not _embedding_configured(),
    reason="EMBEDDING_API_KEY not set",
)

openrouter_configured = pytest.mark.skipif(
    not _openrouter_configured(),
    reason="OPENROUTER_API_KEY not set",
)

docker_available = pytest.mark.skipif(
    not _docker_available(),
    reason="Docker daemon not available",
)

full_stack = pytest.mark.skipif(
    not (_neo4j_available() and _qdrant_available() and _embedding_configured()),
    reason="Neo4j, Qdrant, or EMBEDDING_API_KEY not available",
)

full_stack_with_llm = pytest.mark.skipif(
    not (
        _neo4j_available()
        and _qdrant_available()
        and _embedding_configured()
        and _openrouter_configured()
    ),
    reason="OPENROUTER_API_KEY not set or services unavailable",
)

# ---------------------------------------------------------------------------
# Shared pytest fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def neo4j_client():
    """Live Neo4j client; test is skipped if Neo4j is unavailable."""
    if not _neo4j_available():
        pytest.skip("Neo4j not reachable")

    from analyzer.graph.neo4j_client import Neo4jClient

    c = Neo4jClient(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        username=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
    )
    c.connect()
    yield c
    c.close()


# ---------------------------------------------------------------------------
# Utility helpers (not pytest fixtures)
# ---------------------------------------------------------------------------


def cleanup_repo(client, repository_id: str) -> None:
    """Remove all nodes created for repository_id from Neo4j.

    Used in teardown blocks of E2E tests that write to Neo4j.
    """
    client.execute_query(
        """
        MATCH (r:Repository {id: $repo_id})
        OPTIONAL MATCH (r)-[:CONTAINS]->(f:File)
        OPTIONAL MATCH (f)-[:DEFINES]->(e)
        DETACH DELETE r, f, e
        """,
        {"repo_id": repository_id},
    )
