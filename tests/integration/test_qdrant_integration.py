"""
Integration tests for QdrantStore against a live Qdrant instance.

Automatically skipped when Qdrant is not reachable, so the CI suite stays
green without a running database.

Setup::

    docker compose up -d qdrant
    python -m pytest tests/integration/test_qdrant_integration.py -v
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.vectorstore.qdrant_store import (
    QdrantConfig,
    QdrantError,
    QdrantStore,
    VectorSearchResult,
)


# ---------------------------------------------------------------------------
# Skip marker
# ---------------------------------------------------------------------------


def _qdrant_available() -> bool:
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    try:
        cfg = QdrantConfig(url=url, collection_name="_probe", vector_size=3)
        store = QdrantStore(cfg)
        return store.health_check()
    except Exception:
        return False


qdrant_available = pytest.mark.skipif(
    not _qdrant_available(),
    reason="Qdrant not reachable — run: docker compose up -d qdrant",
)

_TEST_COLLECTION = "legacylens_integration_test"
_DIM = 4  # tiny vectors for speed


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


@pytest.fixture()
def store():
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    cfg = QdrantConfig(url=url, collection_name=_TEST_COLLECTION, vector_size=_DIM)
    s = QdrantStore(cfg)
    s.ensure_collection()
    yield s
    # Cleanup: delete the test collection
    try:
        s._get_client().delete_collection(_TEST_COLLECTION)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@qdrant_available
def test_health_check(store):
    assert store.health_check() is True


@qdrant_available
def test_ensure_collection_idempotent(store):
    """Calling ensure_collection twice must not raise."""
    store.ensure_collection()  # already exists from fixture
    store.ensure_collection()  # idempotent call


@qdrant_available
def test_upsert_and_search(store):
    store.upsert(
        chunk_id="chunk_001",
        vector=[1.0, 0.0, 0.0, 0.0],
        payload={"entity_id": "e1", "entity_name": "alpha", "entity_type": "function"},
    )
    results = store.search([1.0, 0.0, 0.0, 0.0], limit=1)
    assert len(results) == 1
    assert results[0].entity_id == "e1"


@qdrant_available
def test_upsert_score_high_for_identical_vector(store):
    store.upsert("c1", [1.0, 0.0, 0.0, 0.0], {"entity_id": "e1", "entity_name": "calc"})
    results = store.search([1.0, 0.0, 0.0, 0.0], limit=1)
    assert results[0].score > 0.99


@qdrant_available
def test_upsert_batch_and_search(store):
    store.upsert_batch(
        chunk_ids=["c1", "c2", "c3"],
        vectors=[
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
        ],
        payloads=[
            {"entity_id": "e1", "entity_name": "alpha"},
            {"entity_id": "e2", "entity_name": "beta"},
            {"entity_id": "e3", "entity_name": "gamma"},
        ],
    )
    results = store.search([1.0, 0.0, 0.0, 0.0], limit=3)
    assert any(r.entity_id == "e1" for r in results)


@qdrant_available
def test_upsert_is_idempotent(store):
    """Upserting the same chunk twice must not create duplicates."""
    payload = {"entity_id": "e1", "entity_name": "calc"}
    store.upsert("dup_chunk", [1.0, 0.0, 0.0, 0.0], payload)
    store.upsert("dup_chunk", [1.0, 0.0, 0.0, 0.0], payload)
    results = store.search([1.0, 0.0, 0.0, 0.0], limit=10)
    hits = [r for r in results if r.chunk_id == "dup_chunk"]
    assert len(hits) == 1


@qdrant_available
def test_search_with_repository_filter(store):
    store.upsert_batch(
        ["c1", "c2"],
        [[1.0, 0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]],
        [
            {"entity_id": "e1", "repository_id": "repo_A"},
            {"entity_id": "e2", "repository_id": "repo_B"},
        ],
    )
    results = store.search([1.0, 0.0, 0.0, 0.0], limit=10, repository_id="repo_A")
    assert all(r.vector_payload.get("repository_id") == "repo_A" for r in results)


@qdrant_available
def test_delete_by_repository(store):
    store.upsert_batch(
        ["c1", "c2", "c3"],
        [[1.0, 0.0, 0.0, 0.0]] * 3,
        [
            {"entity_id": "e1", "repository_id": "repo_DEL"},
            {"entity_id": "e2", "repository_id": "repo_DEL"},
            {"entity_id": "e3", "repository_id": "repo_KEEP"},
        ],
    )
    store.delete_by_repository("repo_DEL")
    results = store.search([1.0, 0.0, 0.0, 0.0], limit=10)
    del_ids = {r.vector_payload.get("repository_id") for r in results}
    assert "repo_DEL" not in del_ids


@qdrant_available
def test_search_returns_vector_search_results(store):
    store.upsert("c1", [1.0, 0.0, 0.0, 0.0], {"entity_id": "e1"})
    results = store.search([1.0, 0.0, 0.0, 0.0])
    assert all(isinstance(r, VectorSearchResult) for r in results)


@qdrant_available
def test_search_limit_respected(store):
    store.upsert_batch(
        [f"c{i}" for i in range(5)],
        [[float(i % 2), float((i + 1) % 2), 0.0, 0.0] for i in range(5)],
        [{"entity_id": f"e{i}"} for i in range(5)],
    )
    results = store.search([1.0, 0.0, 0.0, 0.0], limit=2)
    assert len(results) <= 2
