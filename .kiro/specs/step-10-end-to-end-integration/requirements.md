# Requirements Document

## Introduction

LegacyLens is a code intelligence platform that indexes source repositories into a Neo4j knowledge graph and a Qdrant vector store, then exposes that data through a FastAPI backend and a React frontend. An end-to-end audit identified ten bugs that, taken together, prevent the system from working at all after a fresh index: Neo4j is never populated (so every graph query returns empty), semantic search calls the wrong endpoint and reads the wrong response field (so it always fails with 404 and renders nothing), the Complexity Heat Map reads the wrong response field (always shows empty), and file paths outside the `C:\projects` mount are never resolved inside the container.

The two secondary issues — silent parse-error swallowing and missing graph statistics in `IndexingStats` — make it impossible to diagnose failures from the API response alone.

---

## Requirements

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN a user triggers `POST /repositories/{id}/index` THEN the system populates Qdrant with code vectors but never writes any File, Class, Function, Method, or relationship nodes to Neo4j, leaving the graph database empty.

1.2 WHEN the `IndexingPipeline.run()` method is called THEN the system executes only Qdrant operations (`ensure_collection`, `delete_by_repository`, `upsert_batch`) and never invokes `GraphBuilder`, so all graph-dependent features (entity listing, context retrieval, explanation, change impact) return empty results after indexing.

1.3 WHEN the frontend `semanticSearch()` function is called THEN the system sends a `POST` request to `/retrieval/semantic`, which does not exist on the backend, returning a 404 error on every semantic search attempt.

1.4 WHEN a semantic search response is received from the backend THEN the system reads `response.results` instead of `response.items`, so even a corrected API call returns zero results and the search page always shows "0 results found".

1.5 WHEN the Complexity Heat Map page loads for a selected repository THEN the system reads `response.data.entities` from the `/graph/entities` response, but the `EntityListResponse` schema exposes the field as `items`, so the entities array is always `undefined` and no complexity data is ever rendered.

1.6 WHEN `GraphRetriever.list_repositories()` is called THEN the system uses `self._client.execute_query()` (a write-transaction path) instead of `self._client.execute_read()`, inconsistent with the documented read-only facade contract and every other method in the same class.

1.7 WHEN the indexing loop encounters a file that cannot be parsed or extracted THEN the system silently discards the error with a bare `except Exception: pass` and no log entry, making parse failures invisible in server logs and in the `IndexResponse` statistics.

1.8 WHEN `IndexingStats` is created THEN the system tracks only Qdrant metrics (`files_processed`, `chunks_created`, `chunks_indexed`, `embedding_batches`) with no fields for Neo4j graph results such as nodes created or relationships created, so the caller cannot report graph construction outcomes in the API response.

1.9 WHEN `IndexResponse` statistics are assembled THEN the system sets `files_processed` to the count of successfully parsed files (after filtering) with no field for the raw discovered-file count from `scan_repository`, so callers cannot distinguish "no files found" from "files found but all failed to parse".

1.10 WHEN a repository path outside `C:\projects\` (such as `C:\Users\hp\OneDrive\...`) is submitted for indexing THEN the system returns the path as-is with backslashes converted to forward slashes but no Docker volume mount mapping, causing `scan_repository` to fail with a path-not-found error inside the container because only `C:\projects` is volume-mounted.

---

### Expected Behavior (Correct)

2.1 WHEN a user triggers `POST /repositories/{id}/index` THEN the system SHALL populate both Qdrant (vectors) and Neo4j (File, Class, Function, Method nodes, and CONTAINS/DEFINES/CALLS/INHERITS relationships) as part of the same indexing operation.

2.2 WHEN `IndexingPipeline.run()` (or the index endpoint) completes the Qdrant upsert THEN the system SHALL invoke `GraphBuilder` with the same `repository_id` and `repo_files`, persisting the full knowledge graph to Neo4j before returning the final `IndexingStats`.

2.3 WHEN the frontend `semanticSearch()` function is called THEN the system SHALL send a `GET` request to `/search/semantic?q=...` (matching the actual backend route defined in `backend/routers/retrieval.py`), eliminating the 404 error.

2.4 WHEN a semantic search response is received from the backend THEN the system SHALL read `response.items` (matching the `SemanticSearchListResponse.items` field) and display those results on the search page.

2.5 WHEN the Complexity Heat Map page loads for a selected repository THEN the system SHALL read `response.data.items` (matching the `EntityListResponse.items` field) so that entity data is correctly extracted and complexity scores are computed and rendered.

2.6 WHEN `GraphRetriever.list_repositories()` is called THEN the system SHALL use `self._client.execute_read()` to execute the repository listing query, consistent with the read-only facade contract stated in the module docstring.

2.7 WHEN the indexing loop encounters a file that cannot be parsed or extracted THEN the system SHALL log the error at `WARNING` level (including file path and exception) and SHALL increment a `files_skipped` counter so that the `IndexResponse` statistics reflect the actual parse outcome.

2.8 WHEN `IndexingStats` is created THEN the system SHALL include fields for graph construction results (at minimum: `graph_nodes_created` and `graph_relationships_created`) so the API response can report Neo4j outcomes alongside Qdrant outcomes.

2.9 WHEN `IndexResponse` statistics are assembled THEN the system SHALL include a `files_discovered` field set to the total count of supported files returned by `scan_repository`, separate from `files_processed` (successfully parsed) so callers can see the full funnel.

2.10 WHEN a repository path that is not under `C:\projects\` is submitted for indexing THEN the system SHALL return a clear, actionable error (HTTP 422) explaining that the path is not reachable inside the Docker container and instructing the user to place the repository under the mounted `C:\projects\` directory or to update the Docker volume mount configuration.

---

### Unchanged Behavior (Regression Prevention)

3.1 WHEN a repository path under `C:\projects\` is submitted for indexing THEN the system SHALL CONTINUE TO translate the Windows path to `/projects/...` and successfully scan and index the repository.

3.2 WHEN `POST /repositories/{id}/index` is called multiple times for the same repository THEN the system SHALL CONTINUE TO be idempotent: existing Qdrant vectors are deleted and re-upserted, and existing Neo4j nodes for that repository are cleared before the new graph is written.

3.3 WHEN `GET /repositories/{id}/files` is called after a successful index THEN the system SHALL CONTINUE TO return the list of `File` nodes belonging to the repository from Neo4j.

3.4 WHEN `GET /repositories/` is called THEN the system SHALL CONTINUE TO return all `Repository` nodes from Neo4j.

3.5 WHEN `GET /search/entities?q=<query>` is called THEN the system SHALL CONTINUE TO return a `SearchResultListResponse` with matching entities from the graph, unaffected by the semantic search endpoint change.

3.6 WHEN a repository path is already a Unix-style `/projects/...` path THEN the system SHALL CONTINUE TO pass it through unchanged without double-conversion.

3.7 WHEN `IndexingPipeline.run()` encounters an embedding failure for one batch THEN the system SHALL CONTINUE TO log the error, skip that batch, and proceed with remaining batches, returning a `partial` status in `IndexingStats`.

3.8 WHEN `GET /repositories/{id}/index/status` is called for a repository that has not been indexed THEN the system SHALL CONTINUE TO return a 200 response with `last_indexed_at: null` and `message: "Repository has not been indexed yet."`.

3.9 WHEN the Complexity Heat Map successfully retrieves entity data THEN the system SHALL CONTINUE TO filter for function and method types, compute the weighted complexity score, and render the heat map grid sorted by descending complexity.

3.10 WHEN `POST /repositories/{id}/reindex` is called THEN the system SHALL CONTINUE TO clear all existing Neo4j and Qdrant data for the repository before running the full index pipeline.

---

## Glossary

| Term | Definition |
|------|------------|
| **Neo4j** | Graph database used to store the code knowledge graph (File, Class, Function, Method nodes and their relationships). |
| **Qdrant** | Vector database used to store code chunk embeddings for semantic search. |
| **IndexingPipeline** | The orchestration layer that coordinates scanning, parsing, embedding, Qdrant upsert, and graph construction for a repository. |
| **GraphBuilder** | Component responsible for writing parsed code entities and relationships into Neo4j. |
| **GraphRetriever** | Read-only facade over the Neo4j client used by API route handlers to query graph data. |
| **IndexingStats** | Dataclass/model that accumulates per-run metrics (files discovered, processed, skipped, chunks created, graph nodes and relationships created). |
| **IndexResponse** | The API response body returned by `POST /repositories/{id}/index`, containing status and an embedded `IndexingStats` object. |
| **SemanticSearchListResponse** | Pydantic response model for semantic search results; exposes results under the field `items`. |
| **EntityListResponse** | Pydantic response model for graph entity listings; exposes entities under the field `items`. |
| **Docker volume mount** | A host-to-container path mapping; only paths under `C:\projects\` are mapped to `/projects/` inside the container. |
| **files_discovered** | Count of all supported source files found by `scan_repository` before any parsing attempt. |
| **files_processed** | Count of files successfully parsed and indexed without error. |
| **files_skipped** | Count of files that encountered a parse or extraction error and were omitted from the index. |
