# Requirements Document

## Introduction

Step 11 is the end-to-end verification layer for LegacyLens. Steps 1–10 delivered a working
system: a FastAPI backend, a Neo4j knowledge graph, a Qdrant vector store, Tree-sitter/CIM
parsing, a hybrid retrieval pipeline, an LLM/RAG explanation service, and a React frontend.

The goal of Step 11 is to prove — through automated tests, Docker validation, and documented
verification procedures — that every component works correctly **together**, from frontend browser
interaction down to Neo4j nodes and Qdrant vectors and back. No existing functionality is replaced
or weakened. All new tests must skip gracefully when the required external services are unavailable
and must never weaken any existing assertion.

The complete pipeline under verification is:

```
Frontend → Backend → Indexing Pipeline → Tree-sitter/CIM
         → Neo4j + Qdrant → Hybrid Retrieval → LLM/OpenRouter
         → Backend Response → Frontend UI
```

---

## Glossary

- **Backend**: The FastAPI application defined in `backend/main.py`, served on port 8000.
- **Indexing_Pipeline**: The `analyzer.pipeline.indexing_pipeline.IndexingPipeline` class that orchestrates chunk → embed → upsert.
- **Neo4j**: The graph database container (`legacylens-neo4j`) storing Repository, File, Class, Function, and Method nodes with CONTAINS, DEFINES, CALLS, and INHERITS relationships.
- **Qdrant**: The vector store container (`legacylens-qdrant`) storing semantic code chunks with `repository_id`, `entity_id`, and stable `chunk_id` payloads.
- **Hybrid_Retriever**: The `analyzer.retrieval.hybrid_retriever.HybridRetriever` class that combines Qdrant vector search with Neo4j graph context enrichment.
- **LLM_Service**: The OpenRouter-backed `analyzer.llm.client.LLMClient` used by `analyzer.rag.explanation_service.ExplanationService`.
- **Frontend**: The React/Vite application in `frontend/`, served on port 3000, communicating with the Backend exclusively through `frontend/src/services/api.js`.
- **Sample_Repo**: The controlled test fixture at `tests/fixtures/sample_repo/` containing `main.py`, `utils.py`, `models.py`, `services.py`, `Hello.java`.
- **E2E_Suite**: The `tests/e2e/` directory containing the eight new end-to-end test modules defined in Requirement 18.
- **Entity_ID**: The stable SHA-256-derived identifier assigned to every CIM entity during extraction; the same value is stored as `entity_id` in Qdrant payloads and as the `id` property on Neo4j nodes.
- **Skip_Guard**: A `pytest.mark.skipif` marker that skips a test when a required external service is not reachable and records an explicit human-readable reason.
- **Health_Check**: The `GET /health` (always 200) and `GET /health/neo4j` (200 OK / 503 unavailable) endpoints defined in `backend/routers/health.py`.
- **Partial_Status**: The indexing run status `"partial"` emitted when some but not all embedding batches succeed.
- **Clean_Start**: The procedure `docker compose down -v && docker compose build --no-cache && docker compose up -d`.

---

## Requirements

### Requirement 1: Docker Environment Validation

**User Story:** As a developer, I want the Docker Compose configuration to be verified automatically, so that I can reproduce the full system on any machine without manual configuration guessing.

#### Acceptance Criteria

1. WHEN the `docker compose config` command is executed against `docker-compose.yml`, THE Verifier SHALL exit with code 0 and produce no error output.
2. WHEN `docker compose build` is run without the `--no-cache` flag, THE Verifier SHALL complete without error for all four services: `neo4j`, `qdrant`, `backend`, and `frontend`.
3. WHEN `docker compose up -d` is run and all health checks pass, THE Verifier SHALL confirm that the `legacylens-neo4j`, `legacylens-qdrant`, `legacylens-backend`, and `legacylens-frontend` containers are all in the `running` state.
4. WHEN a Clean_Start is performed (`docker compose down -v && docker compose build --no-cache && docker compose up -d`), THE Verifier SHALL confirm all four containers reach the `running` state within 120 seconds.
5. THE `test_docker_health.py` E2E test module SHALL validate criteria 1–4 and apply a Skip_Guard when the Docker daemon is not reachable, recording the reason `"Docker daemon not available"`.

---

### Requirement 2: Environment and Secrets Configuration

**User Story:** As a developer, I want all required environment variables documented in `.env.example` and secrets excluded from version control, so that onboarding is self-documenting and no credentials are accidentally committed.

#### Acceptance Criteria

1. THE `.env.example` file SHALL document every environment variable consumed by `backend/config.py`: `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`, `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`, `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION`, `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL`, `OPENROUTER_MODEL`, `OPENROUTER_MAX_TOKENS`, and `OPENROUTER_TEMPERATURE`.
2. THE `.gitignore` file SHALL contain the entry `.env` so that the `.env` file is never tracked by git.
3. THE `.env.example` file SHALL use placeholder values (not real credentials) for all secret fields (`NEO4J_PASSWORD`, `EMBEDDING_API_KEY`, `OPENROUTER_API_KEY`, `QDRANT_API_KEY`).
4. WHEN the Backend logs are inspected at the `INFO` level, THE Backend SHALL NOT emit any environment variable value that matches the pattern of a known secret field.
5. THE `test_docker_health.py` E2E test module SHALL assert that `.env` is listed in `.gitignore` and that `.env.example` contains all 16 required variable names.

---

### Requirement 3: Container Networking

**User Story:** As an operator, I want the Backend container to reach Neo4j and Qdrant by Docker service name, so that the system works identically across different host machines regardless of network topology.

#### Acceptance Criteria

1. WHEN the Backend container is running inside the Docker Compose network, THE Backend SHALL connect to Neo4j using the URI `bolt://neo4j:7687` (resolved by Docker DNS) rather than `bolt://localhost:7687`.
2. WHEN the Backend container is running inside the Docker Compose network, THE Backend SHALL connect to Qdrant using the URL `http://qdrant:6333` rather than `http://localhost:6333`.
3. THE `docker-compose.yml` `backend` service definition SHALL declare the environment overrides `NEO4J_URI: bolt://neo4j:7687` and `QDRANT_URL: http://qdrant:6333` in its `environment` block.
4. WHEN `GET /health/neo4j` is called inside the running Docker Compose stack, THE Backend SHALL return HTTP 200 with `{"status": "ok"}`.

---

### Requirement 4: Health Check Endpoints

**User Story:** As a developer, I want machine-readable health checks for the API and for Neo4j, so that monitoring tools and integration tests can confirm service availability without inspecting logs.

#### Acceptance Criteria

1. WHEN `GET /health` is called and the Backend process is running, THE Backend SHALL return HTTP 200 and a JSON body containing the fields `status`, `service`, and `version`.
2. WHEN `GET /health` is called, THE Backend SHALL set `status` to `"ok"`.
3. WHEN `GET /health/neo4j` is called and Neo4j is reachable, THE Backend SHALL return HTTP 200 and a JSON body containing `{"status": "ok"}`.
4. WHEN `GET /health/neo4j` is called and Neo4j is unreachable, THE Backend SHALL return HTTP 503 and a JSON body containing `{"status": "unavailable"}`.
5. IF `GET /health/neo4j` returns HTTP 503, THEN THE response body SHALL NOT contain the Neo4j password, URI, or username.
6. THE `test_docker_health.py` E2E test module SHALL call `GET /health` and `GET /health/neo4j` against the running stack and assert the response shapes in criteria 1–5.

---

### Requirement 5: Controlled Test Repository Fixture

**User Story:** As a test engineer, I want a small, stable test repository fixture, so that E2E tests produce deterministic, reproducible results without depending on any real production codebase.

#### Acceptance Criteria

1. THE Sample_Repo fixture at `tests/fixtures/sample_repo/` SHALL contain at least the files `main.py`, `utils.py`, `models.py`, and `services.py`.
2. THE `utils.py` fixture file SHALL define at least one standalone function (e.g. `calculate`) so that the indexing pipeline produces a Function node and at least one semantic chunk.
3. THE `models.py` fixture file SHALL define at least one class (e.g. `BaseModel` or `UserModel`) so that the indexing pipeline produces a Class node.
4. THE `main.py` fixture file SHALL import from `utils.py` or `services.py` so that the graph builder can resolve at least one CALLS or CONTAINS relationship.
5. THE Sample_Repo fixture SHALL be version-controlled so that E2E tests produce identical results across machines and CI runs.

---

### Requirement 6: Indexing Pipeline Stage Verification

**User Story:** As a developer, I want every stage of the indexing pipeline verified automatically, so that I can detect regressions in any individual stage without manually inspecting containers.

#### Acceptance Criteria

1. WHEN `POST /repositories/{repository_id}/index` is called with the Sample_Repo path, THE Indexing_Pipeline SHALL execute these stages in order: (a) file discovery via `scan_repository`, (b) language-specific parsing via `parse_python` or `parse_java`, (c) CIM extraction via `extract_python` or `extract_java`, (d) semantic chunking via `CodeChunker`, (e) batch embedding via `EmbeddingClient`, (f) Qdrant upsert via `QdrantStore.upsert_batch`, (g) Neo4j graph construction via `build_repository_graph`.
2. WHEN the Indexing_Pipeline runs against the Sample_Repo, THE Backend SHALL return `statistics.files_discovered >= 1` in the `IndexResponse`.
3. WHEN the Indexing_Pipeline runs against the Sample_Repo, THE Backend SHALL return `statistics.chunks_created >= 1` in the `IndexResponse`.
4. WHEN the Indexing_Pipeline runs against the Sample_Repo with a valid `EMBEDDING_API_KEY`, THE Backend SHALL return `statistics.chunks_indexed >= 1` and `statistics.status` equal to `"completed"` or `"partial"` in the `IndexResponse`.
5. WHEN the Indexing_Pipeline runs against the Sample_Repo, THE Backend SHALL return `statistics.graph_nodes_created >= 1` in the `IndexResponse`.
6. THE `test_indexing_e2e.py` E2E test module SHALL apply a Skip_Guard for the full-stack tests, with reason `"Neo4j, Qdrant, or EMBEDDING_API_KEY not available"`, and SHALL NOT delete or weaken the existing `TestFilesDiscoveredInvariant` property-based tests.

---

### Requirement 7: Neo4j Graph Data Verification

**User Story:** As a developer, I want to verify that indexing produces the correct nodes and relationships in Neo4j, so that graph-based retrieval has accurate data to work with.

#### Acceptance Criteria

1. WHEN the Sample_Repo is indexed, THE Neo4j graph SHALL contain a `Repository` node with `id` equal to the supplied `repository_id`.
2. WHEN the Sample_Repo is indexed, THE Neo4j graph SHALL contain a `File` node for each successfully parsed source file, linked to the `Repository` node via a `CONTAINS` relationship.
3. WHEN the Sample_Repo is indexed, THE Neo4j graph SHALL contain at least one `Function` node linked to the `File` node for `utils.py` via a `DEFINES` relationship.
4. WHEN the Sample_Repo is indexed, THE Neo4j graph SHALL contain at least one `Class` node linked to the `File` node for `models.py` via a `DEFINES` relationship.
5. WHEN `main.py` contains a function call that resolves to a function in `utils.py`, THE Neo4j graph SHALL contain a `CALLS` relationship between the caller and callee entities.
6. WHEN the Sample_Repo contains a class that inherits from another class, THE Neo4j graph SHALL contain an `INHERITS` relationship between the child class and the parent class nodes.
7. THE `test_neo4j_qdrant_consistency.py` E2E test module SHALL verify criteria 1–6 after a fresh indexing run and SHALL apply a Skip_Guard with reason `"Neo4j not reachable"`.

---

### Requirement 8: Qdrant Vector Store Verification

**User Story:** As a developer, I want to verify that the Qdrant collection is correctly populated after indexing, so that semantic search has the right data and dimensions.

#### Acceptance Criteria

1. WHEN the Sample_Repo is indexed, THE Qdrant collection named by `QDRANT_COLLECTION` SHALL exist and report a vector dimension equal to `EMBEDDING_DIMENSION` (default 1536).
2. WHEN the Sample_Repo is indexed with a valid `EMBEDDING_API_KEY`, THE Qdrant collection SHALL contain at least one point for each successfully chunked source file.
3. WHEN a vector search is performed with `repository_id` filter equal to the indexed `repository_id`, THE Qdrant search SHALL return only points whose payload `repository_id` field matches the filter.
4. WHEN a point is retrieved from Qdrant, THE point payload SHALL contain the fields `chunk_id`, `entity_id`, `repository_id`, `file_path`, `language`, and `content`.
5. WHEN the Sample_Repo is re-indexed, THE Qdrant collection SHALL not accumulate duplicate points for the same `chunk_id`; the count of points for `repository_id` SHALL equal the count after the first successful indexing run.
6. THE `test_neo4j_qdrant_consistency.py` E2E test module SHALL verify criteria 1–5 and SHALL apply a Skip_Guard with reason `"Qdrant not reachable or EMBEDDING_API_KEY not set"` for the full-stack tests.

---

### Requirement 9: Neo4j–Qdrant Cross-Store Consistency

**User Story:** As a developer, I want every `entity_id` stored in Qdrant to resolve to a real node in Neo4j, so that hybrid retrieval never returns a dangling reference.

#### Acceptance Criteria

1. WHEN the Sample_Repo is indexed and both stores are populated, THE set of `entity_id` values present in Qdrant points for the given `repository_id` SHALL be a subset of the `id` properties of nodes in Neo4j for the same `repository_id`.
2. WHEN `GET /graph/entity/{entity_id}` is called with an `entity_id` taken from a Qdrant search result, THE Backend SHALL return HTTP 200 and the matching entity — not HTTP 404.
3. THE `test_neo4j_qdrant_consistency.py` E2E test module SHALL sample at least 3 `entity_id` values from Qdrant and verify criterion 2 for each, applying a Skip_Guard with reason `"Full stack not available"`.

---

### Requirement 10: Graph Retrieval Endpoint Verification

**User Story:** As a developer, I want to verify that graph retrieval endpoints return real data from Neo4j after indexing, so that the frontend knowledge graph and code explorer have accurate information.

#### Acceptance Criteria

1. WHEN the Sample_Repo is indexed and `GET /graph/entities?repository_id={id}` is called, THE Backend SHALL return HTTP 200 and an `items` array containing at least one entity.
2. WHEN `GET /graph/entity/{entity_id}` is called with a valid `entity_id` from the indexed Sample_Repo, THE Backend SHALL return HTTP 200 and a JSON body containing `id`, `name`, `label`, and `file_path` fields.
3. WHEN `GET /graph/entity/{entity_id}/context` is called with `depth=2`, THE Backend SHALL return HTTP 200 and a JSON body containing `entity`, `callers`, `callees`, and `related` fields.
4. WHEN `GET /graph/entity/{entity_id}` is called with an `entity_id` that does not exist, THE Backend SHALL return HTTP 404.
5. THE `test_indexing_e2e.py` E2E test module SHALL verify criteria 1–4 using a real Neo4j instance, applying a Skip_Guard with reason `"Neo4j not reachable"`.

---

### Requirement 11: Semantic Search Verification

**User Story:** As a developer, I want to verify that semantic search returns real results from the indexed Sample_Repo, so that I can confirm the embedding, Qdrant, and hybrid retrieval pipeline all function together.

#### Acceptance Criteria

1. WHEN the Sample_Repo is indexed with a valid `EMBEDDING_API_KEY` and `GET /search/semantic?q=calculate&repository_id={id}` is called, THE Backend SHALL return HTTP 200 and an `items` array containing at least one result.
2. WHEN `GET /search/semantic` returns results, EACH result SHALL contain the fields `entity_id`, `entity_name`, `file_path`, `entity_type`, `language`, and `score`.
3. WHEN `GET /search/semantic` returns results, EACH `score` SHALL be a floating-point number in the range `[0.0, 1.0]`.
4. WHEN `GET /search/semantic` is called and the Qdrant service is unavailable, THE Backend SHALL return HTTP 503.
5. WHEN `GET /search/semantic` is called with `?repository_id={id}`, THE Backend SHALL return only results whose `file_path` belongs to the specified repository.
6. THE `test_semantic_search_e2e.py` E2E test module SHALL verify criteria 1–5 and SHALL apply a Skip_Guard with reason `"Qdrant or EMBEDDING_API_KEY not available"` for full-stack tests. Existing tests in `tests/integration/test_semantic_search_integration.py` SHALL NOT be deleted or weakened.

---

### Requirement 12: Hybrid Retrieval Verification

**User Story:** As a developer, I want to verify that hybrid retrieval enriches vector search results with Neo4j graph context, so that the explanation service and chat features receive complete evidence.

#### Acceptance Criteria

1. WHEN the Sample_Repo is indexed and `GET /search/semantic?q=calculate&depth=2` is called, THE Hybrid_Retriever SHALL execute both a Qdrant vector search and a Neo4j graph traversal for each top result.
2. WHEN `GET /search/semantic` returns results with `depth >= 1`, EACH result that has a matching Neo4j entity SHALL include graph context (callers, callees, or related entities) alongside the vector similarity score.
3. WHEN `GET /search/semantic` is called with `?limit=5`, THE Backend SHALL return at most 5 items.
4. WHEN `GET /search/semantic` is called with `?limit=51`, THE Backend SHALL return HTTP 422 (validation error).
5. THE `test_hybrid_retrieval_e2e.py` E2E test module SHALL verify criteria 1–4 and SHALL apply a Skip_Guard with reason `"Full stack (Neo4j + Qdrant + EMBEDDING_API_KEY) not available"`.

---

### Requirement 13: LLM and RAG Explanation Verification

**User Story:** As a developer, I want to verify that the RAG explanation pipeline works when credentials are available and degrades gracefully when they are not, so that the system is safe to run in any environment.

#### Acceptance Criteria

1. WHEN `POST /explain/{entity_id}` is called with a valid `entity_id`, a valid `OPENROUTER_API_KEY`, and all supporting services available, THE Backend SHALL return HTTP 200 and a JSON body containing `explanation`, `entity_id`, and `sources` fields.
2. WHEN `POST /explain/{entity_id}` is called and `OPENROUTER_API_KEY` is not set or empty, THE Backend SHALL return HTTP 503 with a `detail` field that does not contain any credential value.
3. WHEN `POST /explain/{entity_id}` is called with an `entity_id` that does not exist in Neo4j, THE Backend SHALL return HTTP 404.
4. WHEN `POST /explain/{entity_id}` is called and the OpenRouter API returns a non-2xx status, THE Backend SHALL return HTTP 503 with a human-readable error message and SHALL NOT expose the raw upstream error body.
5. WHEN the `test_rag_e2e.py` test checks for a valid LLM response, THE test SHALL apply a Skip_Guard with reason `"OPENROUTER_API_KEY not set or services unavailable"` and SHALL verify criterion 2 unconditionally (without credentials).

---

### Requirement 14: Frontend Real-Data Integration

**User Story:** As a developer, I want to verify that the frontend calls the real FastAPI backend and displays real data, so that users never see hardcoded sample data in the production flow.

#### Acceptance Criteria

1. THE `frontend/src/services/api.js` file SHALL derive `API_BASE_URL` exclusively from `import.meta.env.VITE_API_BASE_URL`, with `http://localhost:8000` as the fallback — no other URL SHALL be hardcoded in production paths.
2. WHEN the frontend `RepositoryManager` page loads, THE Frontend SHALL call `GET /repositories/` and render the response — not a static list.
3. WHEN the frontend `SemanticSearch` page executes a search, THE Frontend SHALL call `GET /search/semantic` with the user's query and render the response — not a static list.
4. WHEN the frontend `KnowledgeGraph` page loads, THE Frontend SHALL call `GET /graph/entities` and render the response — not hardcoded node data.
5. THE `test_frontend_backend_integration.py` E2E test module SHALL verify that the `api.js` service module contains no hardcoded non-localhost URLs and that each page component imports from `../services/api` rather than returning static data.

---

### Requirement 15: Full Browser-Level Flow

**User Story:** As a developer, I want to verify the complete user journey from the browser through the backend to the databases, so that I can confirm the entire system integrates correctly under realistic usage conditions.

#### Acceptance Criteria

1. WHEN a user submits the Sample_Repo path on the `RepositoryManager` page, THE Frontend SHALL call `POST /repositories/{id}/index`, receive an `IndexResponse`, and display `statistics.status` to the user.
2. WHEN a user navigates to the `CodeExplorer` page and selects a repository, THE Frontend SHALL call `GET /repositories/{id}/files` and render the file list from the response.
3. WHEN a user enters a query on the `SemanticSearch` page, THE Frontend SHALL call `GET /search/semantic?q={query}` and render the results from the response.
4. WHEN a user clicks "Explain" on a code entity in the `CodeExplorer` page, THE Frontend SHALL call `POST /explain/{entity_id}` and render the `explanation` field from the response.
5. THE `test_frontend_backend_integration.py` E2E test module SHALL verify criteria 1–4 using HTTP-level calls to a running backend and SHALL apply a Skip_Guard with reason `"Backend not reachable"`.

---

### Requirement 16: Re-indexing Idempotency

**User Story:** As a developer, I want re-indexing to be idempotent, so that calling the index or reindex endpoint multiple times does not accumulate duplicate nodes or vectors.

#### Acceptance Criteria

1. WHEN `POST /repositories/{id}/index` is called twice with the same `repository_id` and `repository_path`, THE Neo4j graph SHALL contain the same number of `File`, `Class`, `Function`, and `Method` nodes after the second call as after the first call (no duplicates).
2. WHEN `POST /repositories/{id}/index` is called twice, THE Qdrant collection SHALL contain the same number of points for that `repository_id` after the second call as after the first call (no duplicates).
3. WHEN `POST /repositories/{id}/reindex` is called, THE Backend SHALL delete all existing Neo4j nodes and Qdrant points for the `repository_id` before re-indexing, so the final count equals a fresh indexing run.
4. WHEN `POST /repositories/{id}/reindex` is called twice, THE graph_nodes_created count in `IndexResponse` SHALL be equal for both calls.
5. THE `test_reindexing_e2e.py` E2E test module SHALL verify criteria 1–4 and SHALL apply a Skip_Guard with reason `"Neo4j not reachable"` for Neo4j-dependent assertions.

---

### Requirement 17: Failure Mode Handling

**User Story:** As an operator, I want every external-service failure to produce a deterministic, informative HTTP error response, so that diagnostic tooling and the frontend can always display a meaningful message rather than crashing.

#### Acceptance Criteria

1. WHEN `GET /health/neo4j` is called and Neo4j is unavailable, THE Backend SHALL return HTTP 503 with `{"status": "unavailable", "detail": "..."}` — never HTTP 500.
2. WHEN `POST /repositories/{id}/index` is called and Qdrant is unavailable, THE Backend SHALL return HTTP 500 with a `detail` field describing the Qdrant failure — the `status` field in any partial `IndexResponse` SHALL be `"failed"`.
3. WHEN `POST /repositories/{id}/index` is called and `EMBEDDING_API_KEY` is invalid or expired, THE Backend SHALL return an `IndexResponse` with `statistics.status` equal to `"partial"` or `"failed"` and a non-empty `statistics.errors` list.
4. WHEN `POST /explain/{entity_id}` is called and OpenRouter is unavailable or returns an error, THE Backend SHALL return HTTP 503 with a `detail` field — never HTTP 200 with a blank explanation.
5. WHEN `POST /repositories/{id}/index` is called with a `repository_path` that is outside the container volume mount, THE Backend SHALL return HTTP 422 with a `detail` field explaining the path constraint.
6. THE `test_indexing_e2e.py` E2E test module SHALL verify criteria 1–5 using controlled mock overrides for the service-unavailability cases and real path validation for criterion 5.

---

### Requirement 18: E2E Test Suite Structure

**User Story:** As a developer, I want a dedicated `tests/e2e/` directory containing focused end-to-end test modules, so that E2E tests are clearly separated from unit and integration tests and can be run independently.

#### Acceptance Criteria

1. THE E2E_Suite SHALL be located at `tests/e2e/` and SHALL contain an `__init__.py` file and the following eight test modules: `test_docker_health.py`, `test_indexing_e2e.py`, `test_neo4j_qdrant_consistency.py`, `test_semantic_search_e2e.py`, `test_hybrid_retrieval_e2e.py`, `test_rag_e2e.py`, `test_frontend_backend_integration.py`, and `test_reindexing_e2e.py`.
2. EVERY test in the E2E_Suite that requires an external service (Neo4j, Qdrant, OpenRouter, the running Backend, or the Docker daemon) SHALL apply a Skip_Guard with an explicit human-readable reason string.
3. THE Skip_Guard reason strings SHALL follow the pattern `"<ServiceName> not reachable"` or `"<EnvVar> not set"` so that CI logs are unambiguous.
4. WHEN the E2E_Suite is run with `pytest tests/e2e/ -v` and no external services are available, ALL tests SHALL either pass or be marked as skipped — none SHALL fail with an error.
5. THE E2E_Suite SHALL NOT import from `tests/unit/` or `tests/integration/` to avoid coupling.
6. THE `pytest.ini` `testpaths` entry SHALL be extended to include `tests/e2e` so that `pytest` discovers the new suite automatically.

---

### Requirement 19: All Test Levels Pass

**User Story:** As a developer, I want every test level (unit, integration, and E2E) to pass without failures or suppressed errors, so that I can merge changes with confidence.

#### Acceptance Criteria

1. WHEN `pytest tests/unit/ -v` is run, ALL existing unit tests SHALL pass with zero failures (existing tests in `tests/unit/` SHALL NOT be modified to remove assertions or weaken conditions).
2. WHEN `pytest tests/integration/ -v` is run, ALL existing integration tests SHALL either pass or be skipped due to unavailable services — none SHALL fail.
3. WHEN `pytest tests/e2e/ -v` is run with no external services, ALL E2E tests SHALL be skipped (not failed) and the skip reason SHALL be printed.
4. WHEN `pytest tests/e2e/ -v` is run with all services available, ALL E2E tests SHALL pass.
5. THE Verifier SHALL NOT modify any existing test file in `tests/unit/` or `tests/integration/` except to add new tests or extend existing test classes with new test methods.

---

### Requirement 20: Docker Clean-Start Verification

**User Story:** As a developer, I want to verify that the system recovers correctly from a complete Docker volume wipe and rebuild, so that fresh deployments and CI environments work reliably.

#### Acceptance Criteria

1. WHEN a Clean_Start is performed (`docker compose down -v && docker compose build --no-cache && docker compose up -d`), THE `neo4j`, `qdrant`, `backend`, and `frontend` containers SHALL all reach the `running` state.
2. WHEN a Clean_Start is followed by `GET /health`, THE Backend SHALL return HTTP 200.
3. WHEN a Clean_Start is followed by `GET /health/neo4j`, THE Backend SHALL return HTTP 200 (after Neo4j finishes its startup healthcheck).
4. WHEN a Clean_Start is followed by indexing the Sample_Repo, THE Indexing_Pipeline SHALL complete with `statistics.status` equal to `"completed"` or `"partial"` and SHALL produce valid Neo4j nodes and Qdrant points.
5. THE `test_docker_health.py` E2E test module SHALL verify criteria 1–4 by calling the running stack endpoints and SHALL apply a Skip_Guard with reason `"Docker daemon not available"`.

---

### Requirement 21: No Hardcoded Sample Data in Production UI

**User Story:** As a developer, I want to verify that no frontend page returns hardcoded mock data when a backend is available, so that users always see real repository data.

#### Acceptance Criteria

1. THE `frontend/src/pages/` source files SHALL NOT contain hardcoded arrays of mock repository names, entity names, or search results that are rendered when `VITE_API_BASE_URL` is configured.
2. THE `frontend/src/pages/Dashboard.jsx` file SHALL call at least one Backend endpoint (e.g., `GET /repositories/`) to populate its displayed data.
3. THE `frontend/src/services/api.js` file SHALL NOT contain any hardcoded repository IDs, entity IDs, or sample data arrays.
4. WHEN a Backend API call returns an empty array, THE Frontend SHALL render an appropriate empty-state message — not a static placeholder list.
5. THE `test_frontend_backend_integration.py` E2E test module SHALL grep the `frontend/src/pages/` and `frontend/src/services/` files for known hardcoded sample strings (e.g., `"sample-repo"`, `"My Repository"`) and SHALL assert none appear in production code paths.

---

### Requirement 22: Pipeline Logging

**User Story:** As an operator, I want every stage of the indexing pipeline to emit a structured log entry, so that I can diagnose failures without attaching a debugger to a running container.

#### Acceptance Criteria

1. WHEN the Indexing_Pipeline executes, THE Backend logger SHALL emit at least one `INFO`-level entry for each of these stages: file discovery, parsing completion, CIM extraction, chunking, embedding, Qdrant upsert, and Neo4j graph build.
2. WHEN an error occurs in any pipeline stage, THE Backend logger SHALL emit an `ERROR`-level entry containing the stage name and a non-empty error message.
3. THE Backend logger SHALL NOT emit the value of `NEO4J_PASSWORD`, `EMBEDDING_API_KEY`, `OPENROUTER_API_KEY`, or `QDRANT_API_KEY` at any log level.
4. WHEN the Backend runs inside Docker, THE log output SHALL be accessible via `docker compose logs backend` with no log entries suppressed.
5. THE `test_indexing_e2e.py` E2E test module SHALL verify criterion 3 by capturing the log output from a test run and asserting that none of the known secret environment variable names appear alongside their values.

---

### Requirement 23: README Documentation

**User Story:** As a new developer, I want the README to cover the full E2E architecture, Docker setup, environment variables, and testing commands, so that I can set up and verify the entire system from the README alone.

#### Acceptance Criteria

1. THE `README.md` SHALL contain a section describing the complete pipeline architecture diagram: `Frontend → Backend → Indexing_Pipeline → Neo4j + Qdrant → Hybrid_Retriever → LLM_Service → Backend → Frontend`.
2. THE `README.md` SHALL contain a Docker setup section documenting the commands `docker compose up -d`, `docker compose down`, and `docker compose logs backend`.
3. THE `README.md` SHALL contain an environment variables section listing all 16 variables from `.env.example` with a description of each.
4. THE `README.md` SHALL contain a testing section documenting `pytest tests/unit/ -v`, `pytest tests/integration/ -v`, and `pytest tests/e2e/ -v` with the prerequisite services for each level.
5. THE `README.md` SHALL contain a troubleshooting section covering at least: Neo4j unreachable, Qdrant unreachable, path outside volume mount (HTTP 422), and missing `EMBEDDING_API_KEY`.

---

### Requirement 24: System Verification Document

**User Story:** As a project stakeholder, I want a `docs/system-verification.md` document that records the environment, services, pipeline stages, test counts, and known issues, so that the verification state is auditable.

#### Acceptance Criteria

1. THE `docs/system-verification.md` file SHALL exist and contain a services table listing `neo4j`, `qdrant`, `backend`, and `frontend` with their ports and health-check commands.
2. THE `docs/system-verification.md` file SHALL contain a pipeline table with one row per Indexing_Pipeline stage: file discovery, parsing, CIM extraction, chunking, embedding, Qdrant upsert, and Neo4j graph build, each with a "verified" status column.
3. THE `docs/system-verification.md` file SHALL contain the test counts for unit, integration, and E2E test suites at the time of Step 11 completion.
4. THE `docs/system-verification.md` file SHALL contain a known-issues section documenting any conditions under which tests are expected to be skipped (e.g., no `EMBEDDING_API_KEY`, no Docker daemon).
5. THE `docs/system-verification.md` file SHALL be kept in version control and SHALL NOT contain any credential values.

---

### Requirement 25: Kiro Spec Artifacts

**User Story:** As a developer, I want the `.kiro/specs/step-11-e2e-system-verification/` directory to contain the complete spec artifacts (requirements, design, tasks), so that the work is fully tracked by the project's spec-driven workflow.

#### Acceptance Criteria

1. THE `.kiro/specs/step-11-e2e-system-verification/` directory SHALL contain `requirements.md`, `design.md`, and `tasks.md` before Step 11 is considered complete.
2. THE `.kiro/specs/step-11-e2e-system-verification/.config.kiro` file SHALL exist and SHALL contain `"workflowType": "requirements-first"` and `"specType": "feature"`.
3. THE `tasks.md` file SHALL contain one task per E2E test module listed in Requirement 18, plus tasks for README update, system-verification document, and Docker clean-start verification.
4. THE spec artifacts SHALL NOT contain any credential values, real API keys, or production paths.
