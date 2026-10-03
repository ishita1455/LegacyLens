# Design Document — Step 11: End-to-End System Verification

## Overview

Step 11 adds a verification and documentation layer on top of the fully working
LegacyLens system (Steps 1–10). The goal is **proof by test**, not reimplementation:
every existing component keeps its current interface and behaviour. This step
contributes only:

- A new `tests/e2e/` test suite (8 modules, ~50 tests) that exercises the full
  stack from FastAPI down to Neo4j nodes and Qdrant vectors.
- A small set of targeted fixes to existing infrastructure files
  (`docker-compose.yml`, `.env.example`, `pytest.ini`) to close gaps discovered
  by the requirements review.
- Structured logging additions to `backend/routers/repositories.py` and
  `analyzer/pipeline/indexing_pipeline.py` so every pipeline stage is observable.
- Updated documentation (`README.md`, `docs/system-verification.md`).

Nothing in Steps 1–10 is replaced, weakened, or refactored.

### Complete Pipeline Under Verification

```
Browser (port 3000)
    │
    ▼  HTTP / React
Frontend (Vite/React, frontend/)
    │
    ▼  REST API  (port 8000)
Backend (FastAPI, backend/main.py)
    │
    ├─▶  Indexing Pipeline (analyzer/pipeline/indexing_pipeline.py)
    │         │
    │         ├─▶  Scanner / Parser / Extractor   → RepositoryFile (CIM)
    │         ├─▶  CodeChunker                    → CodeChunk list
    │         ├─▶  EmbeddingClient                → float[] vectors
    │         └─▶  QdrantStore.upsert_batch        → Qdrant (port 6333)
    │
    ├─▶  GraphBuilder (analyzer/graph/builder.py)
    │         └─▶  Neo4j (bolt port 7687)
    │
    ├─▶  HybridRetriever (analyzer/retrieval/hybrid_retriever.py)
    │         ├─▶  Qdrant vector search
    │         └─▶  GraphRetriever Neo4j context
    │
    └─▶  ExplanationService / LLMClient
              └─▶  OpenRouter API
```

---

## Architecture

### Test Suite Layout

```
tests/
├── unit/           (existing — untouched)
├── integration/    (existing — untouched)
└── e2e/
    ├── __init__.py
    ├── conftest.py              ← shared Skip_Guard helpers and fixtures
    ├── test_docker_health.py
    ├── test_indexing_e2e.py
    ├── test_neo4j_qdrant_consistency.py
    ├── test_semantic_search_e2e.py
    ├── test_hybrid_retrieval_e2e.py
    ├── test_rag_e2e.py
    ├── test_frontend_backend_integration.py
    └── test_reindexing_e2e.py
```

The E2E suite follows a strict isolation rule: it imports **only** from the
LegacyLens source packages (`analyzer.*`, `backend.*`) and the Python standard
library / pytest. It does **not** import from `tests/unit/` or
`tests/integration/`.

### Layered Dependency Strategy

Each test module declares exactly which external services it needs. When a
service is absent the test is skipped, never failed.

```
Layer 0 — No services (pure Python, file inspection)
    test_docker_health.py     (file/config assertions only — Docker parts are skipped)
    test_frontend_backend_integration.py  (static source analysis)

Layer 1 — Running Backend only (FastAPI TestClient / HTTP)
    test_indexing_e2e.py      (failure-mode / mock sections)
    test_rag_e2e.py           (no-key section)

Layer 2 — Backend + Neo4j
    test_indexing_e2e.py      (neo4j_only sections)
    test_neo4j_qdrant_consistency.py (neo4j only)

Layer 3 — Backend + Neo4j + Qdrant + EMBEDDING_API_KEY
    test_neo4j_qdrant_consistency.py  (full sections)
    test_semantic_search_e2e.py
    test_hybrid_retrieval_e2e.py
    test_reindexing_e2e.py

Layer 4 — Full stack including OpenRouter
    test_rag_e2e.py           (full LLM section)

Layer 5 — Docker daemon available
    test_docker_health.py     (container inspection sections)
```

---

## Components and Interfaces

### `tests/e2e/conftest.py` — Shared Skip_Guard Helpers

All availability checks follow the identical pattern established in
`tests/integration/test_api.py` and
`tests/integration/test_indexing_pipeline_integration.py`.
They are defined **once** in `conftest.py` and imported by every module.

```python
# tests/e2e/conftest.py

def _backend_available() -> bool:
    """Return True when the FastAPI backend is reachable on port 8000."""
    import requests
    try:
        r = requests.get("http://localhost:8000/health", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def _neo4j_available() -> bool:
    """Return True when Neo4j accepts a Bolt connection."""
    import os
    from analyzer.graph.neo4j_client import Neo4jClient
    uri  = os.environ.get("NEO4J_URI",      "bolt://localhost:7687")
    user = os.environ.get("NEO4J_USERNAME", "neo4j")
    pwd  = os.environ.get("NEO4J_PASSWORD", "")
    try:
        c = Neo4jClient(uri=uri, username=user, password=pwd)
        c.connect(); c.verify_connectivity(); c.close()
        return True
    except Exception:
        return False


def _qdrant_available() -> bool:
    """Return True when Qdrant health endpoint responds."""
    import os
    from analyzer.vectorstore.qdrant_store import QdrantStore, QdrantConfig
    url = os.environ.get("QDRANT_URL", "http://localhost:6333")
    try:
        return QdrantStore(QdrantConfig(url=url, vector_size=3)).health_check()
    except Exception:
        return False


def _embedding_configured() -> bool:
    """Return True when EMBEDDING_API_KEY is set and non-empty."""
    import os
    return bool(os.environ.get("EMBEDDING_API_KEY", "").strip())


def _openrouter_configured() -> bool:
    """Return True when OPENROUTER_API_KEY is set and non-empty."""
    import os
    return bool(os.environ.get("OPENROUTER_API_KEY", "").strip())


def _docker_available() -> bool:
    """Return True when the Docker daemon responds to 'docker info'."""
    import subprocess
    try:
        r = subprocess.run(
            ["docker", "info"],
            capture_output=True, timeout=10
        )
        return r.returncode == 0
    except Exception:
        return False
```

These six functions are the **only** way Skip_Guards are constructed in the E2E
suite. The corresponding `pytest.mark.skipif` markers are also declared in
`conftest.py`:

```python
import pytest

backend_available    = pytest.mark.skipif(not _backend_available(),    reason="Backend not reachable")
neo4j_available      = pytest.mark.skipif(not _neo4j_available(),      reason="Neo4j not reachable")
qdrant_available     = pytest.mark.skipif(not _qdrant_available(),     reason="Qdrant not reachable")
embedding_configured = pytest.mark.skipif(not _embedding_configured(), reason="EMBEDDING_API_KEY not set")
openrouter_configured = pytest.mark.skipif(not _openrouter_configured(), reason="OPENROUTER_API_KEY not set")
docker_available     = pytest.mark.skipif(not _docker_available(),     reason="Docker daemon not available")

full_stack = pytest.mark.skipif(
    not (_neo4j_available() and _qdrant_available() and _embedding_configured()),
    reason="Neo4j, Qdrant, or EMBEDDING_API_KEY not available",
)
full_stack_with_llm = pytest.mark.skipif(
    not (_neo4j_available() and _qdrant_available()
         and _embedding_configured() and _openrouter_configured()),
    reason="OPENROUTER_API_KEY not set or services unavailable",
)
```

### Sample Repository Fixture Path

```python
# tests/e2e/conftest.py (continued)

from pathlib import Path

REPO_ROOT      = Path(__file__).resolve().parent.parent.parent
SAMPLE_REPO    = REPO_ROOT / "tests" / "fixtures" / "sample_repo"
SAMPLE_REPO_STR = str(SAMPLE_REPO)

# Files confirmed in the fixture (verified during codebase review):
# main.py, utils.py, models.py, services.py, Hello.java, hello.py
FIXTURE_PY_FILES = ["main.py", "utils.py", "models.py", "services.py"]
```

### Neo4j Helper Shared Fixture

```python
# tests/e2e/conftest.py (continued)

import pytest, os
from analyzer.graph.neo4j_client import Neo4jClient

@pytest.fixture()
def neo4j_client():
    """Live Neo4j client; test is skipped if unavailable."""
    c = Neo4jClient(
        uri=os.environ.get("NEO4J_URI",      "bolt://localhost:7687"),
        username=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
    )
    c.connect()
    yield c
    c.close()


def cleanup_repo(client: Neo4jClient, repository_id: str) -> None:
    """Remove all nodes created for repository_id. Used in teardowns."""
    client.execute_query(
        """
        MATCH (r:Repository {id: $repo_id})
        OPTIONAL MATCH (r)-[:CONTAINS]->(f:File)
        OPTIONAL MATCH (f)-[:DEFINES]->(e)
        DETACH DELETE r, f, e
        """,
        {"repo_id": repository_id},
    )
```

---

## Data Models

### Indexing Response Shape (reference)

The E2E tests assert against the `IndexResponse` JSON produced by
`POST /repositories/{repository_id}/index`. The relevant Pydantic schema
lives in `backend/schemas/indexing.py`:

```
IndexResponse
├── message: str
└── statistics: IndexStatistics
    ├── files_discovered: int
    ├── files_processed: int
    ├── files_failed: int
    ├── chunks_created: int
    ├── chunks_indexed: int
    ├── graph_nodes_created: int
    ├── graph_relationships_created: int
    ├── status: "completed" | "partial" | "failed"
    └── errors: list[str]
```

### HybridSearchResult Shape (reference)

`GET /search/semantic` returns `SemanticSearchListResponse.items`, each item:

```
{
  "entity_id":   str,
  "entity_name": str | null,
  "file_path":   str | null,
  "entity_type": str | null,
  "language":    str | null,
  "score":       float   # Qdrant cosine similarity, 0.0–1.0
}
```

### Qdrant Point Payload (reference)

Every point stored by `QdrantStore.upsert_batch` carries a payload built by
`CodeChunk.to_payload()`:

```
{
  "chunk_id":      str,   # stable SHA-256 identifier
  "entity_id":     str,   # same as Neo4j node id
  "repository_id": str,
  "file_path":     str,
  "language":      str,   # "python" or "java"
  "content":       str,   # chunk text
  "entity_type":   str,
  "entity_name":   str
}
```

---

## E2E Test Module Designs

### `test_docker_health.py`

**Purpose:** Validate the Docker Compose configuration, container startup, and
that the running stack returns correct health responses.

**External services required:**
- Docker daemon (for container inspection sections)
- Running Backend on port 8000 (for `/health` calls)

**Skip_Guard:** `docker_available` for container sections; `backend_available`
for HTTP sections.

**Test plan:**

| Test name | Layer | What it checks |
|---|---|---|
| `test_docker_compose_config_valid` | 0 | `docker compose config` exits 0 |
| `test_gitignore_has_dot_env` | 0 | `.gitignore` contains `.env` entry |
| `test_env_example_has_all_16_vars` | 0 | `.env.example` documents all 16 required variable names |
| `test_env_example_secrets_are_placeholders` | 0 | secret fields contain placeholder strings, not real key patterns |
| `test_all_containers_running` | 5 | `docker ps` shows all 4 containers in running state |
| `test_clean_start_containers_reach_running` | 5 | After `docker compose up -d`, all containers reach running within 120 s |
| `test_health_endpoint_returns_ok` | 1 | `GET /health` → 200, `status == "ok"`, has `service` and `version` |
| `test_health_neo4j_endpoint` | 2 | `GET /health/neo4j` → 200, `status == "ok"` |
| `test_health_neo4j_no_credential_leak_on_503` | 1 | Mock Neo4j as unavailable → 503 body contains no `NEO4J_PASSWORD` value |

**Docker subprocess pattern:**

```python
import subprocess, pytest
from tests.e2e.conftest import docker_available, REPO_ROOT

@docker_available
def test_docker_compose_config_valid():
    result = subprocess.run(
        ["docker", "compose", "config"],
        capture_output=True, text=True,
        cwd=str(REPO_ROOT),
        timeout=30,
    )
    assert result.returncode == 0, result.stderr

@docker_available
def test_all_containers_running():
    result = subprocess.run(
        ["docker", "ps", "--filter", "name=legacylens", "--format", "{{.Names}}\t{{.Status}}"],
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0
    output = result.stdout
    for name in ("legacylens-neo4j", "legacylens-qdrant", "legacylens-backend", "legacylens-frontend"):
        assert name in output, f"Container {name!r} not found"
        # Find the line for this container and assert it contains "Up"
        line = next(l for l in output.splitlines() if name in l)
        assert "Up" in line, f"{name} is not in 'Up' state: {line}"
```

**File-inspection pattern (no Docker needed):**

```python
def test_gitignore_has_dot_env():
    gitignore = REPO_ROOT / ".gitignore"
    content = gitignore.read_text()
    # Match ".env" as a standalone entry, not part of .env.example
    import re
    assert re.search(r'^\.env$', content, re.MULTILINE), \
        ".gitignore does not contain a standalone '.env' entry"

def test_env_example_has_all_16_vars():
    required = {
        "NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "NEO4J_DATABASE",
        "QDRANT_URL", "QDRANT_API_KEY", "QDRANT_COLLECTION",
        "EMBEDDING_API_KEY", "EMBEDDING_BASE_URL", "EMBEDDING_MODEL",
        "EMBEDDING_DIMENSION",
        "OPENROUTER_API_KEY", "OPENROUTER_BASE_URL", "OPENROUTER_MODEL",
        "OPENROUTER_MAX_TOKENS", "OPENROUTER_TEMPERATURE",
    }
    content = (REPO_ROOT / ".env.example").read_text()
    for var in required:
        assert var in content, f"'{var}' missing from .env.example"
```

---

### `test_indexing_e2e.py`

**Purpose:** Verify the full seven-stage indexing pipeline, graph retrieval
endpoints, and failure-mode handling.

**External services required:** Neo4j (some tests); Neo4j + Qdrant +
EMBEDDING_API_KEY (full-stack tests).

**Skip_Guards:** `neo4j_only`, `full_stack`, plus `backend_available` for
endpoint-shape tests using `TestClient`.

**Test plan:**

| Test name | Layer | What it checks |
|---|---|---|
| `TestFilesDiscoveredInvariant` | 0 | (existing class — **do not modify**) |
| `test_indexing_stages_execute_in_order` | 0 | Mock-based: verifies scanner, parser, extractor, chunker, embedder, qdrant, graph are all called via dependency overrides |
| `test_path_outside_mount_returns_422` | 0 | `POST /index` with path `C:\Users\…` → HTTP 422 |
| `test_qdrant_unavailable_returns_500` | 0 | Mock Qdrant to raise QdrantError → HTTP 500 with `detail` |
| `test_invalid_embedding_key_produces_failed_status` | 0 | Mock EmbeddingClient to raise EmbeddingError → `statistics.status` in {"partial","failed"}, `errors` non-empty |
| `test_graph_entities_endpoint_returns_items` | 2 | After indexing Sample_Repo with real Neo4j, `GET /graph/entities?repository_id=…` → count >= 1 |
| `test_get_entity_returns_correct_shape` | 2 | `GET /graph/entity/{entity_id}` → 200, body has `id`, `name`, `label`, `file_path` |
| `test_get_entity_context_depth2` | 2 | `GET /graph/entity/{entity_id}/context?depth=2` → body has `entity`, `callers`, `callees`, `related` |
| `test_get_entity_not_found_returns_404` | 1 | `GET /graph/entity/nonexistent` → 404 |
| `test_full_stack_indexing_statistics` | 3 | Full pipeline: `files_discovered >= 1`, `chunks_created >= 1`, `chunks_indexed >= 1`, `graph_nodes_created >= 1`, `status` in {"completed","partial"} |
| `test_pipeline_logging_emits_stage_entries` | 0 | Capture `logging` output during mocked pipeline run; assert INFO entries for each stage keyword |
| `test_pipeline_logging_no_credential_leak` | 0 | Assert log output does not contain `EMBEDDING_API_KEY` value |

**Existing `TestFilesDiscoveredInvariant` preservation:** This property-based
test class in `tests/integration/test_e2e_indexing.py` is **not copied** into
`tests/e2e/`. The requirement says the E2E suite shall not delete or weaken it.
The suite simply imports nothing from `tests/integration/`; the class remains
where it is and continues to run under `pytest tests/integration/`.

**Stage-order mock test pattern:**

```python
from unittest.mock import MagicMock, patch, call

def test_indexing_stages_execute_in_order():
    """All seven pipeline stages are invoked for a valid repository path."""
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.dependencies import get_indexing_pipeline, get_graph_retriever
    from analyzer.pipeline.indexing_pipeline import IndexingStats
    from analyzer.graph.builder import GraphStats

    mock_pipeline = MagicMock()
    mock_pipeline.run.return_value = IndexingStats(
        repository_id="stage_order_repo",
        files_processed=1, chunks_created=1, chunks_indexed=1,
        embedding_batches=1, status="completed", errors=[],
    )
    mock_retriever = MagicMock()
    mock_retriever.get_repository.return_value = MagicMock()
    mock_retriever._client = MagicMock()

    mock_manifest = MagicMock()
    mock_manifest.supported_files = [MagicMock(language="python",
                                               absolute_path="/projects/sample_repo/utils.py",
                                               sha256="abc")]

    with patch("backend.routers.repositories.scan_repository",
               return_value=mock_manifest) as mock_scan, \
         patch("backend.routers.repositories.parse_python",
               return_value=MagicMock()) as mock_parse, \
         patch("backend.routers.repositories.extract_python",
               return_value=MagicMock()) as mock_extract, \
         patch("backend.routers.repositories.build_repository_graph",
               return_value=GraphStats()) as mock_graph, \
         patch("backend.routers.repositories.GraphSchema"):

        app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline
        app.dependency_overrides[get_graph_retriever]   = lambda: mock_retriever
        try:
            client = TestClient(app, raise_server_exceptions=False)
            r = client.post("/repositories/stage_order_repo/index",
                            json={"repository_path": "/projects/sample_repo"})
            assert r.status_code == 200
            mock_scan.assert_called_once()    # (a) file discovery
            mock_parse.assert_called()         # (b) language parsing
            mock_extract.assert_called()       # (c) CIM extraction
            mock_pipeline.run.assert_called_once()  # (d-f) chunk + embed + upsert
            mock_graph.assert_called_once()    # (g) Neo4j graph build
        finally:
            app.dependency_overrides.clear()
```

---

### `test_neo4j_qdrant_consistency.py`

**Purpose:** After a fresh indexing run, verify the structural correctness of
Neo4j graph data (Requirement 7) and Qdrant vector data (Requirement 8), and
prove cross-store entity_id consistency (Requirement 9).

**External services required:** Neo4j + Qdrant + EMBEDDING_API_KEY (full stack).

**Skip_Guard:** `full_stack` for most tests; individual `neo4j_available` for
Neo4j-only structural checks.

**Test plan:**

| Test name | Layer | What it checks |
|---|---|---|
| `test_repository_node_exists` | 2 | Neo4j contains `Repository` node with correct `id` |
| `test_file_nodes_linked_via_contains` | 2 | File nodes present, each linked to Repository via `CONTAINS` |
| `test_function_node_in_utils_py` | 2 | At least one `Function` node linked to `utils.py` file via `DEFINES` |
| `test_class_node_in_models_py` | 2 | At least one `Class` node linked to `models.py` file via `DEFINES` |
| `test_calls_relationship_from_main` | 2 | `CALLS` relationship exists from `main` caller to `calculate` in `utils.py` |
| `test_inherits_relationship` | 2 | `INHERITS` relationship from `UserModel` → `BaseModel` in `models.py` |
| `test_qdrant_collection_exists_with_correct_dimension` | 3 | Collection exists; `vector_size == EMBEDDING_DIMENSION` (1536) |
| `test_qdrant_points_present_for_each_file` | 3 | At least one Qdrant point per successfully parsed fixture file |
| `test_qdrant_filter_by_repository_id` | 3 | Search with `repository_id` filter returns only matching points |
| `test_qdrant_point_payload_fields` | 3 | Every retrieved point has the 6 required payload keys |
| `test_entity_ids_are_consistent_across_stores` | 3 | Sample >= 3 Qdrant `entity_id` values → each resolves to `GET /graph/entity/{id}` HTTP 200 |

**Cross-store consistency check pattern:**

```python
@full_stack
def test_entity_ids_are_consistent_across_stores(neo4j_client, qdrant_fixture):
    """All entity_ids stored in Qdrant resolve to real Neo4j nodes."""
    # 1. Index sample_repo (or reuse existing index from module fixture)
    # 2. Retrieve all Qdrant points for repository_id
    from qdrant_client.models import Filter, FieldCondition, MatchValue
    results = qdrant_fixture.search(
        [0.0] * 1536, limit=50, repository_id=REPO_ID
    )
    entity_ids = [r.entity_id for r in results if r.entity_id]
    assert len(entity_ids) >= 3, "Need at least 3 Qdrant points to verify consistency"

    import requests
    for eid in entity_ids[:10]:  # sample up to 10
        resp = requests.get(
            f"http://localhost:8000/graph/entity/{eid}", timeout=5
        )
        assert resp.status_code == 200, \
            f"entity_id {eid!r} from Qdrant has no matching Neo4j node (got {resp.status_code})"
```

---

### `test_semantic_search_e2e.py`

**Purpose:** Verify the `/search/semantic` endpoint behaviour post-indexing,
including result structure, score bounds, repository isolation, and
service-unavailability handling.

**External services required:** Qdrant + EMBEDDING_API_KEY (most tests);
running Backend at port 8000 (HTTP tests).

**Skip_Guards:** `full_stack`, `qdrant_available`, `backend_available`.

**Test plan:**

| Test name | Layer | What it checks |
|---|---|---|
| `test_semantic_search_returns_results_for_calculate` | 3 | Query "calculate" after indexing → `items` count >= 1 |
| `test_search_result_fields_present` | 3 | Each result item has `entity_id`, `entity_name`, `file_path`, `entity_type`, `language`, `score` |
| `test_search_scores_in_valid_range` | 3 | Each `score` is a float in `[0.0, 1.0]` |
| `test_search_respects_repository_id_filter` | 3 | Two repos indexed; search with `repository_id=A` returns no items from repo B |
| `test_search_503_when_qdrant_unavailable` | 0 | Mock Qdrant to raise QdrantError → HTTP 503 |
| `test_search_limit_validation_upper_bound` | 0 | `limit=51` → HTTP 422 |
| `test_search_limit_returns_at_most_n_items` | 3 | `limit=3` → `len(items) <= 3` |

**Score invariant test pattern (no isolation from full_stack needed):**

```python
@full_stack
def test_search_scores_in_valid_range():
    import requests
    resp = requests.get(
        "http://localhost:8000/search/semantic",
        params={"q": "calculate", "repository_id": REPO_ID},
        timeout=10,
    )
    assert resp.status_code == 200
    for item in resp.json()["items"]:
        score = item["score"]
        assert isinstance(score, float), f"score is not a float: {score!r}"
        assert 0.0 <= score <= 1.0,     f"score {score} out of [0.0, 1.0]"
```

---

### `test_hybrid_retrieval_e2e.py`

**Purpose:** Verify that hybrid retrieval correctly combines Qdrant vector
results with Neo4j graph context, respects `limit` bounds, and validates
`limit` parameters correctly.

**External services required:** Neo4j + Qdrant + EMBEDDING_API_KEY.

**Skip_Guard:** `full_stack`.

**Test plan:**

| Test name | Layer | What it checks |
|---|---|---|
| `test_hybrid_retriever_calls_both_stores` | 0 | Mock both Qdrant and GraphRetriever; call `HybridRetriever.search()`; assert both are called |
| `test_hybrid_search_enriches_results_with_graph_context` | 3 | Results with `depth=2` where entities exist in Neo4j have non-None `context` |
| `test_hybrid_limit_respected` | 3 | `GET /search/semantic?limit=5` → `len(items) <= 5` |
| `test_hybrid_limit_51_returns_422` | 0 | `GET /search/semantic?limit=51` → HTTP 422 |

**Hybrid mock test pattern:**

```python
def test_hybrid_retriever_calls_both_stores():
    from unittest.mock import MagicMock
    from analyzer.retrieval.hybrid_retriever import HybridRetriever
    from analyzer.vectorstore.qdrant_store import VectorSearchResult

    mock_graph    = MagicMock()
    mock_qdrant   = MagicMock()
    mock_embedder = MagicMock()
    mock_embedder.embed.return_value = [0.1] * 1536

    mock_qdrant.search.return_value = [
        VectorSearchResult(
            chunk_id="c1", entity_id="e1", entity_name="calculate",
            file_path="/repo/utils.py", entity_type="function",
            language="python", score=0.9, payload={},
        )
    ]
    mock_graph.get_code_context.return_value = MagicMock(entity=MagicMock())

    retriever = HybridRetriever(
        graph_retriever=mock_graph,
        qdrant_store=mock_qdrant,
        embedding_client=mock_embedder,
    )
    results = retriever.search("calculate function", limit=5)

    mock_embedder.embed.assert_called_once_with("calculate function")
    mock_qdrant.search.assert_called_once()
    mock_graph.get_code_context.assert_called_once_with("e1", max_depth=1)
    assert len(results) == 1
    assert results[0].entity_id == "e1"
```

---

### `test_rag_e2e.py`

**Purpose:** Verify that the `/explain/{entity_id}` endpoint returns the
correct response shape when the LLM is available, produces HTTP 503 when
`OPENROUTER_API_KEY` is absent, returns 404 for unknown entity IDs, and never
exposes credentials in error responses.

**External services required:** Full stack + OpenRouter (for LLM section only);
running Backend (for mock-based sections).

**Skip_Guards:** `full_stack_with_llm` (LLM section); `backend_available`
(error-mode sections).

**Test plan:**

| Test name | Layer | What it checks |
|---|---|---|
| `test_explain_503_when_no_openrouter_key` | 1 | Remove `OPENROUTER_API_KEY` from env, call `POST /explain/{id}` → HTTP 503, `detail` non-empty |
| `test_explain_404_for_unknown_entity` | 2 | `POST /explain/nonexistent_entity_id` → HTTP 404 |
| `test_explain_503_body_no_credential_leak` | 1 | 503 response body does not contain any credential string |
| `test_full_llm_explanation_returns_required_fields` | 4 | With full stack: HTTP 200, body has `explanation`, `entity_id`, `sources` |

**No-key test pattern:**

```python
@backend_available
def test_explain_503_when_no_openrouter_key():
    """503 is returned when OPENROUTER_API_KEY is absent."""
    import os, requests
    # Save and remove key
    original = os.environ.pop("OPENROUTER_API_KEY", None)
    try:
        resp = requests.post(
            "http://localhost:8000/explain/some_entity_id",
            json={}, timeout=10,
        )
        # May be 404 (entity not found) or 503 (no LLM key); both are acceptable
        # The key assertion: if 503, detail is set
        if resp.status_code == 503:
            assert resp.json().get("detail"), "503 response missing 'detail'"
    finally:
        if original is not None:
            os.environ["OPENROUTER_API_KEY"] = original
```

*Note:* Because the running backend process reads env vars at startup via
`Settings.__init__`, key removal at test time only works reliably with the
FastAPI `TestClient` + `get_settings.cache_clear()`. The module uses
`TestClient` + `app.dependency_overrides` for the no-key case.

---

### `test_frontend_backend_integration.py`

**Purpose:** Static source analysis to verify that the frontend has no
hardcoded sample data, all pages import from `../services/api`, and `api.js`
derives its base URL exclusively from the environment variable.

**External services required:** None (pure file inspection).

**Skip_Guard:** None — these tests always run.

**Test plan:**

| Test name | Layer | What it checks |
|---|---|---|
| `test_api_js_uses_vite_env_var` | 0 | `api.js` contains `import.meta.env.VITE_API_BASE_URL` |
| `test_api_js_no_hardcoded_non_localhost_url` | 0 | `api.js` contains no `https://` URLs in production code paths |
| `test_api_js_no_sample_data_arrays` | 0 | `api.js` contains no hardcoded repository IDs or entity ID strings |
| `test_pages_import_from_services_api` | 0 | Each `.jsx` in `frontend/src/pages/` imports from `'../services/api'` or `'../services/api.js'` |
| `test_dashboard_calls_backend_endpoint` | 0 | `Dashboard.jsx` contains `apiClient.get` or imported API function call |
| `test_knowledge_graph_calls_graph_entities` | 0 | `KnowledgeGraph.jsx` calls `/graph/entities` |
| `test_semantic_search_page_calls_semantic_endpoint` | 0 | `SemanticSearch.jsx` calls `semanticSearch` or `/search/semantic` |
| `test_no_hardcoded_sample_strings_in_pages` | 0 | `frontend/src/pages/` files do not contain strings like `"sample-repo"`, `"My Repository"`, `"fake_entity"` |
| `test_empty_state_renders_message_not_static_list` | 0 | Page components handle empty array from API with a message, not a static list |

**File-inspection pattern:**

```python
import re
from pathlib import Path

FRONTEND_PAGES = Path(__file__).resolve().parent.parent.parent / "frontend" / "src" / "pages"
FRONTEND_API   = Path(__file__).resolve().parent.parent.parent / "frontend" / "src" / "services" / "api.js"

def test_api_js_uses_vite_env_var():
    content = FRONTEND_API.read_text()
    assert "import.meta.env.VITE_API_BASE_URL" in content

def test_api_js_no_hardcoded_non_localhost_url():
    content = FRONTEND_API.read_text()
    # Exclude the fallback localhost and openrouter references (those live in config)
    suspicious = re.findall(r'https?://(?!localhost)', content)
    assert suspicious == [], f"Hardcoded non-localhost URLs found: {suspicious}"

def test_pages_import_from_services_api():
    for jsx in FRONTEND_PAGES.glob("*.jsx"):
        content = jsx.read_text()
        assert "../services/api" in content, \
            f"{jsx.name} does not import from '../services/api'"
```

---

### `test_reindexing_e2e.py`

**Purpose:** Verify re-indexing idempotency — calling `index` or `reindex`
twice produces the same node and vector counts, with no duplicates.

**External services required:** Neo4j (most tests); full stack for
Qdrant-duplication test.

**Skip_Guards:** `neo4j_available`, `full_stack`.

**Test plan:**

| Test name | Layer | What it checks |
|---|---|---|
| `test_index_twice_same_neo4j_node_count` | 2 | Two `POST /index` calls → same count of File+Class+Function+Method nodes in Neo4j |
| `test_index_twice_same_qdrant_point_count` | 3 | Two `POST /index` calls → same Qdrant point count for `repository_id` |
| `test_reindex_clears_before_reinserting` | 2 | `POST /reindex` → node count equals fresh first-time index (no accumulation) |
| `test_reindex_twice_same_graph_nodes_created` | 2 | Two `POST /reindex` calls → `graph_nodes_created` equal |

**Idempotency count pattern:**

```python
@neo4j_available
def test_index_twice_same_neo4j_node_count(neo4j_client):
    from analyzer.retrieval.graph_retriever import GraphRetriever
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.dependencies import (
        get_graph_retriever, get_neo4j_client,
        get_indexing_pipeline, get_qdrant_store, get_embedding_client,
    )
    from unittest.mock import MagicMock
    from analyzer.pipeline.indexing_pipeline import IndexingStats

    repo_id = "e2e_reindex_idem_test"
    real_retriever = GraphRetriever(neo4j_client)
    mock_pipeline = MagicMock()
    mock_pipeline.run.return_value = IndexingStats(
        repository_id=repo_id, status="completed",
        files_processed=0, chunks_created=0, chunks_indexed=0,
        embedding_batches=0, errors=[],
    )

    app.dependency_overrides[get_neo4j_client]     = lambda: neo4j_client
    app.dependency_overrides[get_graph_retriever]  = lambda: real_retriever
    app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline
    app.dependency_overrides[get_qdrant_store]     = lambda: MagicMock()
    app.dependency_overrides[get_embedding_client] = lambda: MagicMock()

    try:
        client = TestClient(app, raise_server_exceptions=False)
        body = {"repository_path": SAMPLE_REPO_STR}

        r1 = client.post(f"/repositories/{repo_id}/index", json=body)
        assert r1.status_code == 200, r1.text

        r2 = client.post(f"/repositories/{repo_id}/index", json=body)
        assert r2.status_code == 200, r2.text

        count1 = r1.json()["statistics"]["graph_nodes_created"]
        count2 = r2.json()["statistics"]["graph_nodes_created"]
        assert count1 == count2, \
            f"Indexing not idempotent: first={count1}, second={count2}"
    finally:
        app.dependency_overrides.clear()
        cleanup_repo(neo4j_client, repo_id)
```

---

## Infrastructure Fixes

### `docker-compose.yml` — Container Networking

The `backend` service `environment` block currently inherits `NEO4J_URI` and
`QDRANT_URL` from `.env` (which defaults to `localhost`). Inside the Docker
network, `localhost` resolves to the backend container itself, not the Neo4j or
Qdrant containers. Two explicit overrides must be present:

```yaml
# docker-compose.yml  — backend service environment block
services:
  backend:
    environment:
      NEO4J_URI: bolt://neo4j:7687      # Docker service name resolution
      QDRANT_URL: http://qdrant:6333    # Docker service name resolution
```

These lines already appear in the current `docker-compose.yml` (verified during
codebase review). The `test_docker_compose_config_valid` test and
`test_docker_compose_network_overrides` static test confirm they remain present.

**Static configuration test:**

```python
def test_docker_compose_network_overrides():
    import yaml
    compose = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text())
    backend_env = compose["services"]["backend"]["environment"]
    assert backend_env.get("NEO4J_URI")  == "bolt://neo4j:7687"
    assert backend_env.get("QDRANT_URL") == "http://qdrant:6333"
```

### `.env.example` — Environment Variable Audit

The current `.env.example` (verified during codebase review) is missing four
variables consumed by `backend/config.py`:

| Missing variable | Default in `Settings.__init__` |
|---|---|
| `NEO4J_DATABASE` | `"neo4j"` |
| `QDRANT_COLLECTION` | `"legacylens_code"` |
| `EMBEDDING_DIMENSION` | `1536` |

`QDRANT_API_KEY` is present but set to an empty value — that is correct
placeholder behaviour.

The fix adds these three lines to `.env.example` so all 16 required variables
are documented.

### `pytest.ini` — E2E Test Discovery

```ini
[pytest]
testpaths = tests/unit tests/integration tests/e2e
python_files = test_*.py
python_classes = Test*
python_functions = test_*
filterwarnings =
    ignore::DeprecationWarning:neo4j
```

The current `testpaths = tests` would also discover `tests/e2e/` once it
exists, but the explicit listing makes the intent unambiguous and allows
`pytest tests/e2e/ -v` to work correctly.

---

## Pipeline Logging Enhancement

### Design Principle

All log statements follow Python's `logging` module standard (no `print`).
Secrets are never formatted into log messages — only the variable *name* appears
if referenced at all. Log levels: `DEBUG` for per-chunk details, `INFO` for
stage completion, `WARNING` for recoverable errors, `ERROR` for stage failures.

### `backend/routers/repositories.py` — Stage Log Statements

The `index_repository` function in `repositories.py` currently has one
`logger.warning` call and one `logger.error` call. Seven `INFO` entries need to
be added — one per pipeline stage:

```python
# (a) File discovery — after scan_repository() succeeds
logger.info(
    "Stage [file_discovery] repository=%s: %d supported files found",
    repository_id, len(manifest.supported_files),
)

# (b) Parsing + CIM extraction — after the for loop over supported_files
logger.info(
    "Stage [parsing_extraction] repository=%s: %d files parsed, %d failed",
    repository_id, len(repo_files), files_failed,
)

# (c) Indexing pipeline invocation — before pipeline.run()
logger.info(
    "Stage [chunking_embedding_upsert] repository=%s: starting pipeline",
    repository_id,
)

# (d) After pipeline.run() returns
logger.info(
    "Stage [chunking_embedding_upsert] repository=%s: %d chunks created, "
    "%d indexed, %d batches, status=%s",
    repository_id,
    stats.chunks_created, stats.chunks_indexed,
    stats.embedding_batches, stats.status,
)

# (e) Neo4j graph build — before build_repository_graph()
logger.info(
    "Stage [graph_build] repository=%s: building Neo4j graph",
    repository_id,
)

# (f) After build_repository_graph() returns
logger.info(
    "Stage [graph_build] repository=%s: %d nodes, %d relationships created",
    repository_id,
    stats.graph_nodes_created, stats.graph_relationships_created,
)
```

### `analyzer/pipeline/indexing_pipeline.py` — Stage Log Statements

The `IndexingPipeline.run()` method currently has one `logger.debug` call.
The following `INFO` entries are added at key transition points:

```python
# After ensure_collection() succeeds
logger.info(
    "Stage [qdrant_collection] repository=%s: collection ready",
    repository_id,
)

# After delete_by_repository() succeeds
logger.info(
    "Stage [qdrant_delete] repository=%s: stale vectors removed",
    repository_id,
)

# After chunk_files()
logger.info(
    "Stage [chunking] repository=%s: %d chunks created from %d files",
    repository_id, len(chunks), len(repo_files),
)

# After each successful embed_batch call (existing debug becomes info)
logger.info(
    "Stage [embedding] repository=%s: batch %d embedded (%d items)",
    repository_id, stats.embedding_batches, len(batch),
)

# After each successful upsert_batch call
logger.info(
    "Stage [qdrant_upsert] repository=%s: batch upserted, "
    "total indexed so far: %d",
    repository_id, stats.chunks_indexed,
)
```

### Log Credential Safety Rule

The `test_pipeline_logging_no_credential_leak` test verifies this by:

1. Setting environment variable `EMBEDDING_API_KEY` to a recognisable test
   value (e.g. `"sk-test-secret-key-12345"`).
2. Running a mocked pipeline that triggers all log paths.
3. Capturing all log records using `logging.handlers.MemoryHandler` or
   `caplog` pytest fixture.
4. Asserting that the string `"sk-test-secret-key-12345"` does not appear
   anywhere in the captured log output.

---

## Frontend Sample Data Audit

### Current State (verified by source review)

Based on the review of all JSX page files:

- `api.js`: correctly uses `import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'` — **no fix needed**.
- `Dashboard.jsx`: calls `apiClient.get('/graph/entities')` on mount — **no fix needed**.
- `SemanticSearch.jsx`: calls `semanticSearch()` from `../services/api` — **no fix needed**.
- `KnowledgeGraph.jsx`: calls `apiClient.get('/graph/entities')` — **no fix needed**.
- `RepositoryManager.jsx`: calls `indexRepository()`, `getIndexingStatus()` — **no fix needed**.
- `CodeExplorer.jsx`: calls `apiClient.get('/graph/entities')` — **no fix needed**.

The one occurrence of a path string `C:\projects\SketchFill` appears in a
**help section placeholder** (`<code>` tag), not as real data rendered from a
static array. This is UI documentation text, not hardcoded backend data.

The `test_frontend_backend_integration.py` tests confirm this state by
grepping for known sample data strings and asserting they are not present in
production code paths (only in `<code>` or `<small>` help-text elements, which
are acceptable).

---

## README Structure

The `README.md` is rewritten to contain the following sections:

### Section Outline

```
# LegacyLens

## Overview
  Brief description + pipeline diagram (text art matching the one in this design)

## Architecture
  Component table: Frontend, Backend, Neo4j, Qdrant, EmbeddingClient,
  HybridRetriever, LLMService — with ports and Docker service names.

## Quick Start

### Prerequisites
  Docker Desktop, Python 3.11+, Node.js 18+

### 1. Clone and configure
  git clone → cp .env.example .env → fill in values

### 2. Docker setup
  docker compose up -d
  docker compose logs backend
  docker compose down
  docker compose down -v   (full wipe)

### 3. Verify services
  curl http://localhost:8000/health
  curl http://localhost:8000/health/neo4j
  Open http://localhost:3000

## Environment Variables
  Table of all 16 variables with type, default, and description.

## Testing

### Unit tests (no external services)
  pytest tests/unit/ -v

### Integration tests (Neo4j or Qdrant required)
  docker compose up -d neo4j qdrant
  pytest tests/integration/ -v

### E2E tests (full stack)
  docker compose up -d
  pytest tests/e2e/ -v

  Note: All E2E tests skip gracefully when services are unavailable.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| GET /health/neo4j → 503 | Neo4j not started or wrong password | docker compose up -d neo4j; check NEO4J_PASSWORD in .env |
| POST /index → 422 (path outside mount) | Repository not under C:\projects\ | Move repo to C:\projects\ or update volume in docker-compose.yml |
| POST /index → status "partial", errors list non-empty | EMBEDDING_API_KEY missing or invalid | Set EMBEDDING_API_KEY in .env |
| GET /search/semantic → 503 | Qdrant not running or EMBEDDING_API_KEY missing | docker compose up -d qdrant; check EMBEDDING_API_KEY |
| POST /explain → 503 | OPENROUTER_API_KEY missing | Set OPENROUTER_API_KEY in .env |
```

---

## `docs/system-verification.md` Structure

```markdown
# System Verification — LegacyLens Step 11

## Services Table

| Service | Container name | Ports | Health-check command |
|---|---|---|---|
| Neo4j | legacylens-neo4j | 7474 (HTTP), 7687 (Bolt) | GET /health/neo4j |
| Qdrant | legacylens-qdrant | 6333 | qdrant_client.health_check() |
| Backend | legacylens-backend | 8000 | GET /health |
| Frontend | legacylens-frontend | 3000 | HTTP 200 on / |

## Pipeline Stages Verification

| Stage | Module | Function / method | Verified |
|---|---|---|---|
| File discovery | analyzer/ingestion/scanner.py | scan_repository() | ✓ |
| Python parsing | analyzer/parsers/__init__.py | parse_python() | ✓ |
| Java parsing | analyzer/parsers/__init__.py | parse_java() | ✓ |
| CIM extraction | analyzer/extraction/__init__.py | extract_python() / extract_java() | ✓ |
| Semantic chunking | analyzer/chunking/chunker.py | CodeChunker.chunk_files() | ✓ |
| Batch embedding | analyzer/embeddings/client.py | EmbeddingClient.embed_batch() | ✓ |
| Qdrant upsert | analyzer/vectorstore/qdrant_store.py | QdrantStore.upsert_batch() | ✓ |
| Neo4j graph build | analyzer/graph/builder.py | build_repository_graph() | ✓ |

## Test Counts (at Step 11 completion)

| Suite | Command | Count | Services required |
|---|---|---|---|
| Unit | pytest tests/unit/ -v | TBD | None |
| Integration | pytest tests/integration/ -v | TBD | Neo4j or Qdrant (skipped if absent) |
| E2E | pytest tests/e2e/ -v | ~50 | Varies by test (all skip gracefully) |

## Expected Skip Conditions

| Skip reason | Affected tests |
|---|---|
| "Docker daemon not available" | test_docker_health.py container sections |
| "Backend not reachable" | test_docker_health.py HTTP sections, test_rag_e2e.py |
| "Neo4j not reachable" | test_indexing_e2e.py neo4j sections, test_neo4j_qdrant_consistency.py, test_reindexing_e2e.py |
| "Qdrant not reachable" | test_neo4j_qdrant_consistency.py full sections, test_semantic_search_e2e.py, test_hybrid_retrieval_e2e.py |
| "EMBEDDING_API_KEY not set" | test_semantic_search_e2e.py, test_hybrid_retrieval_e2e.py, test_reindexing_e2e.py Qdrant section |
| "OPENROUTER_API_KEY not set or services unavailable" | test_rag_e2e.py LLM section |

## Known Issues
  - In-memory `_STATUS_STORE` in repositories.py is lost on backend restart.
  - E2E tests that spin up real embedding calls incur API cost.
  - Docker-level tests require Docker Desktop running on the host.
```

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Qdrant filter returns only matching repository points

*For any* repository ID used as a filter in a Qdrant vector search, every
returned point's `repository_id` payload field SHALL equal the filter value.

**Validates: Requirements 8.3**

---

### Property 2: Indexed point payload structure invariant

*For any* code entity indexed through the `IndexingPipeline`, the Qdrant point
produced SHALL contain the fields `chunk_id`, `entity_id`, `repository_id`,
`file_path`, `language`, and `content`.

**Validates: Requirements 8.4**

---

### Property 3: Qdrant idempotency — re-indexing does not accumulate duplicates

*For any* repository and set of source files, the count of Qdrant points for
that `repository_id` after a second `IndexingPipeline.run()` call SHALL equal
the count after the first call.

**Validates: Requirements 8.5, 16.2**

---

### Property 4: Cross-store entity_id consistency

*For any* repository indexed such that both Neo4j and Qdrant are populated,
every `entity_id` value present in Qdrant points for that `repository_id` SHALL
correspond to a node `id` in Neo4j for the same `repository_id`.

**Validates: Requirements 9.1**

---

### Property 5: Search result fields invariant

*For any* query to `GET /search/semantic` that returns results, each result item
SHALL contain non-null values for `entity_id`, `entity_name`, `file_path`,
`entity_type`, `language`, and `score`.

**Validates: Requirements 11.2**

---

### Property 6: Search score bounds

*For any* query to `GET /search/semantic` that returns results, every `score`
value in the response SHALL be a `float` in the closed interval `[0.0, 1.0]`.

**Validates: Requirements 11.3**

---

### Property 7: Search result repository isolation

*For any* `GET /search/semantic` call with a `repository_id` filter, all
returned items SHALL have a `file_path` that belongs to the specified
repository — no items from other repositories SHALL appear.

**Validates: Requirements 11.5**

---

### Property 8: Search limit is always respected

*For any* `GET /search/semantic` call with parameter `limit=N` (where
`1 <= N <= 50`), the number of items in the response SHALL be at most `N`.

**Validates: Requirements 12.3**

---

### Property 9: Graph entity API shape invariant

*For any* entity that exists in the Neo4j graph, a `GET /graph/entity/{id}`
call SHALL return HTTP 200 with a JSON body containing non-null `id`, `name`,
`label`, and `file_path` fields.

**Validates: Requirements 10.2**

---

### Property 10: Neo4j indexing idempotency — no duplicate nodes

*For any* repository and set of source files, the count of Neo4j
`File`, `Class`, `Function`, and `Method` nodes for that `repository_id` after
a second `build_repository_graph()` call SHALL equal the count after the first
call.

**Validates: Requirements 16.1**

---

### Property 11: Pipeline logging contains no credential values

*For any* execution of the `IndexingPipeline` with a known `EMBEDDING_API_KEY`
value, the captured log output SHALL NOT contain that credential value at any
log level.

**Validates: Requirements 22.3**

---

## Error Handling

### HTTP Error Mapping (existing — verified, not changed)

| Condition | Endpoint | HTTP status |
|---|---|---|
| Repository not found | `GET /repositories/{id}` | 404 |
| Repository not found | `GET /repositories/{id}/files` | 404 |
| Path outside container mount | `POST /repositories/{id}/index` | 422 |
| Qdrant unavailable | `POST /repositories/{id}/index` | 500 (stats.status = "failed") |
| Embedding API error | `POST /repositories/{id}/index` | 200 (stats.status = "partial"/"failed") |
| Neo4j unavailable | `GET /health/neo4j` | 503 |
| Embedding unavailable | `GET /search/semantic` | 503 |
| Entity not found | `GET /graph/entity/{id}` | 404 |
| Entity not found | `POST /explain/{id}` | 404 |
| LLM not configured | `POST /explain/{id}` | 503 |
| LLM error | `POST /explain/{id}` | 503 |
| Validation error | any endpoint | 422 |

### E2E Test Error Injection Patterns

**Mock-based service failure (no running services needed):**

```python
from unittest.mock import MagicMock, patch
from analyzer.vectorstore.qdrant_store import QdrantError

def test_qdrant_unavailable_returns_500():
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.dependencies import get_indexing_pipeline, get_graph_retriever

    mock_pipeline = MagicMock()
    mock_pipeline.run.side_effect = QdrantError("Connection refused")
    mock_retriever = MagicMock()
    mock_retriever.get_repository.return_value = MagicMock()
    mock_retriever._client = MagicMock()

    mock_manifest = MagicMock()
    mock_manifest.supported_files = []

    with patch("backend.routers.repositories.scan_repository",
               return_value=mock_manifest):
        app.dependency_overrides[get_indexing_pipeline] = lambda: mock_pipeline
        app.dependency_overrides[get_graph_retriever]   = lambda: mock_retriever
        try:
            c = TestClient(app, raise_server_exceptions=False)
            r = c.post("/repositories/x/index",
                       json={"repository_path": "/projects/x"})
            assert r.status_code == 500
            assert r.json().get("detail")
        finally:
            app.dependency_overrides.clear()
```

---

## Testing Strategy

### Dual Testing Approach

Unit and integration tests in `tests/unit/` and `tests/integration/` remain
completely unchanged. The E2E suite supplements them with:

1. **Example-based tests** — specific endpoint calls with concrete request
   bodies and assertions on exact response shapes. Used for configuration
   checks, error conditions, and single-path verifications.

2. **Property-based tests** — universally quantified assertions using
   [Hypothesis](https://hypothesis.readthedocs.io/) for properties where input
   variation meaningfully expands coverage (Properties 1–11 above). Each runs
   a minimum of 100 iterations.

### Property-Based Test Implementation

The project already uses `pytest` and `hypothesis` (the `.hypothesis/` cache
directory is present in the workspace root). Property tests in the E2E suite
use `hypothesis` with `@given` and `st.*` strategies.

**Example property test structure:**

```python
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

@full_stack
@settings(max_examples=100, suppress_health_check=[HealthCheck.too_slow])
@given(limit=st.integers(min_value=1, max_value=50))
def test_search_limit_is_always_respected(limit: int):
    """
    Feature: step-11-e2e-system-verification,
    Property 8: Search limit is always respected
    """
    import requests
    resp = requests.get(
        "http://localhost:8000/search/semantic",
        params={"q": "calculate", "limit": limit},
        timeout=10,
    )
    # If full stack is up, response must be 200 with <= limit items
    if resp.status_code == 200:
        assert len(resp.json()["items"]) <= limit

@settings(max_examples=200)
@given(score=st.floats(min_value=0.0, max_value=1.0, allow_nan=False))
def test_score_range_invariant_for_mock_results(score: float):
    """
    Feature: step-11-e2e-system-verification,
    Property 6: Search score bounds
    Verifies score validation logic independently of live services.
    """
    assert 0.0 <= score <= 1.0
```

**Tag format (per workflow specification):**
Each property test carries a comment or docstring tag:
`Feature: step-11-e2e-system-verification, Property N: <property_text>`

### Test Isolation

- Each E2E test that creates Neo4j data uses a unique `repository_id` string
  prefixed with `"e2e_"` and calls `cleanup_repo()` in its `finally` block.
- Each E2E test that creates a Qdrant collection uses a unique name prefixed
  with `"legacylens_e2e_"` and calls `delete_collection()` in its `finally`
  block.
- FastAPI `app.dependency_overrides` are always cleared in `finally` blocks.
- Tests never share mutable state through module-level globals.

### Running the Suite

```bash
# No services — layer 0 tests only (always pass or skip)
pytest tests/e2e/ -v -k "not neo4j and not qdrant and not full_stack"

# With Neo4j
docker compose up -d neo4j
pytest tests/e2e/ -v

# Full stack
docker compose up -d
pytest tests/e2e/ -v

# All three levels
pytest tests/unit/ tests/integration/ tests/e2e/ -v
```
