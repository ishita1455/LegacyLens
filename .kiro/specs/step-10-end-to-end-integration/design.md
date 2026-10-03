# Step-10 End-to-End Integration Bugfix Design

## Overview

Ten bugs prevent LegacyLens from functioning correctly after a fresh index. Together they
break the entire data pipeline: Neo4j is never populated (bugs 1 and 5), semantic search
always returns 404 and renders nothing (bugs 2 and 3), the Complexity Heat Map always shows
empty (bug 4), error visibility is suppressed (bugs 6 and 7), API statistics are incomplete
(bugs 7 and 8), and repositories outside the Docker volume mount path produce unhelpful
failures (bug 8 and its path-checking companion).

The fix strategy is deliberately minimal: change only what is broken, touch no interfaces
that already work, and add new fields rather than replace existing ones to maintain
backward compatibility.

---

## Glossary

- **Bug_Condition (C)**: The input state or code path that triggers a defect.
- **Property (P)**: The correct observable behavior for inputs matching C.
- **Preservation**: Behaviors that must remain identical for inputs where C does not hold.
- **IndexingPipeline**: `analyzer/pipeline/indexing_pipeline.py` — orchestrates chunk → embed → Qdrant upsert. By design it never touches Neo4j.
- **GraphBuilder / build_repository_graph**: `analyzer/graph/builder.py` — persists RepositoryFile objects to Neo4j; returns `GraphStats`.
- **GraphStats**: Dataclass with fields `files_processed`, `classes`, `functions`, `methods`, `calls_resolved`, `calls_unresolved`, `inheritance_relationships`.
- **IndexingStats**: Dataclass in `indexing_pipeline.py` — tracks Qdrant-side metrics and is now extended to carry graph-side metrics and parse-failure counts.
- **IndexStatistics**: Pydantic schema in `backend/schemas/indexing.py` — the JSON serialisation of `IndexingStats`.
- **translate_to_container_path**: `backend/utils/path_utils.py` — maps `C:\projects\...` Windows paths to `/projects/...` container paths.
- **semanticSearch**: JavaScript function in `frontend/src/services/api.js` — sends the search request to the backend.
- **SemanticSearch.jsx**: React page component that calls `semanticSearch()` and renders results.
- **ComplexityVisualization.jsx**: React page component that calls `/graph/entities` and renders the heat map.

---

## Bug Details

### Bug 1 — IndexingPipeline never calls GraphBuilder

**Bug Condition:**

```
FUNCTION isBugCondition_1(call)
  INPUT: call to POST /repositories/{id}/index or POST /repositories/{id}/reindex
  OUTPUT: boolean

  RETURN pipeline.run() IS called
         AND build_repository_graph() IS NOT called
         AND Neo4j contains zero File/Class/Function/Method nodes for this repository
END FUNCTION
```

**Examples:**
- `POST /repositories/my-repo/index` with a valid Python repo → Qdrant gets vectors, Neo4j stays empty.
- `GET /repositories/my-repo/files` after indexing → returns `[]` even though files were scanned.
- `GET /graph/entities?repository_id=my-repo` → returns `{"items": [], "count": 0}`.

**Root cause:** `IndexingPipeline.__init__` receives only `qdrant_store`, `embedding_client`, and an optional `chunker`. Its docstring explicitly states "Only Qdrant data modified — Neo4j graph never touched." The `build_repository_graph` call was never placed anywhere — not in the pipeline and not in the index endpoint.

---

### Bug 2 — semanticSearch uses POST /retrieval/semantic (wrong method and wrong path)

**Bug Condition:**

```
FUNCTION isBugCondition_2(request)
  INPUT: frontend API call from semanticSearch()
  OUTPUT: boolean

  RETURN request.method = "POST"
         AND request.path = "/retrieval/semantic"
END FUNCTION
```

**Examples:**
- User types "payment logic" and clicks Search → browser sends `POST /retrieval/semantic` → 404.
- Backend never receives the query; no results are ever returned.

**Root cause:** The actual backend route is `GET /search/semantic?q=...` (defined in `backend/routers/retrieval.py`). The `semanticSearch` function was written against a route that does not exist.

---

### Bug 3 — SemanticSearch.jsx reads response.results instead of response.items

**Bug Condition:**

```
FUNCTION isBugCondition_3(response)
  INPUT: JSON response object from GET /search/semantic
  OUTPUT: boolean

  RETURN response.results IS undefined
         AND response.items IS defined
         AND UI reads response.results
END FUNCTION
```

**Examples:**
- Even after fixing Bug 2, search returns 0 results because `response.results` is `undefined`.
- `SemanticSearchListResponse` schema has field `items: List[SemanticSearchResultResponse]`, not `results`.

**Root cause:** The frontend field name doesn't match the backend schema field name.

---

### Bug 4 — ComplexityVisualization.jsx reads response.data.entities instead of response.data.items

**Bug Condition:**

```
FUNCTION isBugCondition_4(response)
  INPUT: JSON response object from GET /graph/entities
  OUTPUT: boolean

  RETURN response.data.entities IS undefined
         AND response.data.items IS defined
         AND UI reads response.data.entities
END FUNCTION
```

**Examples:**
- Complexity Heat Map page loads, `entities` is `undefined`, `complexItems` is computed from an empty array, heat map shows nothing.
- `EntityListResponse` schema has field `items: List[EntityResponse]`, not `entities`.

**Root cause:** Same field name mismatch pattern as Bug 3.

---

### Bug 5 — GraphRetriever.list_repositories uses execute_query (write path)

**Bug Condition:**

```
FUNCTION isBugCondition_5(method_call)
  INPUT: call to GraphRetriever.list_repositories()
  OUTPUT: boolean

  RETURN method = "execute_query"  // write transaction
         AND module_docstring states "execute_read exclusively"
END FUNCTION
```

**Examples:**
- `GET /repositories/` executes a read query through the write-transaction driver session.
- Every other method in `GraphRetriever` uses `execute_read`; this one is inconsistent.

**Root cause:** The `list_repositories` method was written with `execute_query` instead of `execute_read`. The class docstring and module docstring both state that the retriever uses `execute_read` exclusively.

---

### Bug 6 — Silent parse errors in the index endpoint

**Bug Condition:**

```
FUNCTION isBugCondition_6(exception)
  INPUT: exception raised while parsing a source file
  OUTPUT: boolean

  RETURN exception IS caught
         AND no log entry IS written
         AND no counter IS incremented
END FUNCTION
```

**Examples:**
- A malformed Python file in the repo → parsing raises `SyntaxError` → silently swallowed → no warning in server logs, no `files_failed` count in the API response.
- Operator sees `"files_processed": 5` but cannot tell whether 3 files were skipped.

**Root cause:** The `except Exception: pass` block in `index_repository` discards all parse failures with no logging or counting.

---

### Bug 7 — IndexingStats missing graph metrics and discovery/failure counts

**Bug Condition:**

```
FUNCTION isBugCondition_7(stats)
  INPUT: IndexingStats returned after indexing
  OUTPUT: boolean

  RETURN stats.graph_nodes_created IS missing
         AND stats.graph_relationships_created IS missing
         AND stats.files_discovered IS missing
         AND stats.files_failed IS missing
END FUNCTION
```

**Examples:**
- API response has `chunks_indexed: 42` but no way to know how many Neo4j nodes were created.
- `files_processed: 5` but impossible to tell whether 10 files were discovered and 5 failed.

**Root cause:** `IndexingStats` was designed for Qdrant-only metrics. Graph integration and failure counting were never added.

---

### Bug 8 — Paths outside C:\projects cause cryptic container failures

**Bug Condition:**

```
FUNCTION isBugCondition_8(path)
  INPUT: repository_path string from IndexRequest
  OUTPUT: boolean

  RETURN path DOES NOT start with "C:\projects\" (or C:/projects/)
         AND path DOES NOT start with "/projects/"
         AND translate_to_container_path(path) returns path unchanged
         AND scan_repository() is called with an inaccessible container path
END FUNCTION
```

**Examples:**
- `repository_path: "C:\\Users\\hp\\OneDrive\\Dokumen\\LegacyLens"` → translated to `C:/Users/hp/OneDrive/Dokumen/LegacyLens` (no mapping) → `scan_repository` raises `RepositoryScanError` with a confusing OS-level message.
- User has no indication that only `C:\projects` is volume-mounted.

**Root cause:** `translate_to_container_path` only maps `C:\projects\...` paths. For all other Windows paths it returns the path with backslashes normalised to forward slashes, which is still not reachable inside the container.

---

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- `POST /repositories/{id}/index` for a path under `C:\projects\` continues to translate correctly to `/projects/...` and succeeds.
- `IndexingPipeline.run()` Qdrant logic (ensure_collection, delete_by_repository, embed, upsert) is unchanged.
- Idempotency: calling index twice deletes and re-upserts Qdrant vectors; the GraphBuilder already uses `MERGE` so Neo4j is also idempotent.
- `GET /repositories/{id}/index/status` continues to return `last_indexed_at: null` for unindexed repos.
- `POST /repositories/{id}/reindex` continues to clear existing Neo4j data before re-indexing.
- `GET /search/entities?q=<query>` (entity name search) is unaffected by the semantic search endpoint change.
- All existing fields of `IndexStatistics` (`files_processed`, `chunks_created`, `chunks_indexed`, `embedding_batches`, `status`, `errors`) continue to be returned.
- Mouse clicks and all non-search interactions in the frontend are unaffected.
- The Complexity Heat Map's filter, scoring, color, and sort logic is unchanged; only the response field name is corrected.

---

## Hypothesized Root Cause

1. **Missing GraphBuilder integration point**: The index endpoint was implemented in phases; the Qdrant pipeline was completed first and the Neo4j graph build step was never added. The pipeline's own docstring correctly scopes it to Qdrant only, so the fix belongs in the endpoint, not the pipeline.

2. **Frontend written against a non-existent route**: `POST /retrieval/semantic` looks like a plausible retrieval endpoint but the actual router uses `GET /search/semantic`. The frontend was probably written speculatively before the backend route was finalized.

3. **Schema field name inconsistency**: Both `SemanticSearchListResponse.items` and `EntityListResponse.items` use the `items` convention, but the frontend references `results` and `entities` respectively — likely copied from an earlier draft of the schema.

4. **execute_query vs execute_read oversight**: `list_repositories` was added to `GraphRetriever` after the rest of the methods and the write-path method was used by mistake.

5. **Bare except swallowing parse errors**: A common pattern to avoid crashing on bad files, but without the logging and counter that make it useful.

6. **Incremental schema growth**: `IndexingStats` was built for Qdrant metrics only; graph fields and discovery/failure counts were deferred and never added.

7. **Volume mount assumption not enforced at API boundary**: `translate_to_container_path` was written to handle the known case (`C:\projects`) but returns ungated output for all other inputs. The enforcement gate (an HTTP 422 with an actionable message) was never placed before `scan_repository`.

---

## Correctness Properties

Property 1: Bug Condition — Neo4j Graph Is Populated After Indexing

_For any_ call to `POST /repositories/{id}/index` or `POST /repositories/{id}/reindex` where
`pipeline.run()` completes without a `"failed"` status, the fixed endpoint SHALL also invoke
`build_repository_graph()` with the same `repository_id` and `repo_files`, causing Neo4j to
contain at least one File node for each successfully parsed source file, plus all Class,
Function, Method, CONTAINS, DEFINES, CALLS, and INHERITS nodes and relationships extracted
from those files.

**Validates: Requirements 2.1, 2.2**

Property 2: Bug Condition — Semantic Search Uses Correct Endpoint

_For any_ call to the frontend `semanticSearch(query, limit, depth, repositoryId)` function,
the fixed code SHALL send a `GET` request to `/search/semantic` with `q`, `limit`, `depth`,
and (optionally) `repository_id` as query parameters, receiving a response with field `items`
that is then passed to `setResults`.

**Validates: Requirements 2.3, 2.4**

Property 3: Bug Condition — Complexity Heat Map Reads Correct Field

_For any_ response from `GET /graph/entities`, the fixed `ComplexityVisualization.jsx` SHALL
read `response.data.items` (not `response.data.entities`) to obtain the entity array, so that
the filter and scoring logic operates on the actual entity list.

**Validates: Requirements 2.5**

Property 4: Bug Condition — list_repositories Uses Read Transaction

_For any_ call to `GraphRetriever.list_repositories()`, the fixed method SHALL use
`self._client.execute_read()` (not `execute_query`), consistent with the read-only facade
contract documented in the class and module docstrings.

**Validates: Requirements 2.6**

Property 5: Bug Condition — Parse Failures Are Logged and Counted

_For any_ source file that raises an exception during parsing in the index endpoint, the fixed
code SHALL emit a `WARNING`-level log entry containing the file path and exception, increment
`files_failed`, and continue processing remaining files. The final `IndexResponse` SHALL
include `files_discovered` and `files_failed` so callers can observe the full parse funnel.

**Validates: Requirements 2.7, 2.9**

Property 6: Bug Condition — Out-of-Mount Paths Return HTTP 422

_For any_ `repository_path` submitted to the index endpoint that is not reachable inside the
Docker container (i.e., it is not under `C:\projects\` and not already a `/projects/...` path),
the fixed endpoint SHALL return HTTP 422 with a message explaining the volume mount constraint
before calling `scan_repository`.

**Validates: Requirements 2.10**

Property 7: Preservation — Indexed Stats Include Graph Metrics

_For any_ successful indexing run, the `IndexResponse.statistics` object SHALL contain all
existing Qdrant fields unchanged AND additionally include `graph_nodes_created`,
`graph_relationships_created`, `files_discovered`, and `files_failed` with accurate counts.

**Validates: Requirements 2.8, 3.2**

Property 8: Preservation — Paths Under C:\projects\ Continue to Work

_For any_ `repository_path` under `C:\projects\`, the fixed endpoint SHALL continue to
translate it to `/projects/...` and complete indexing successfully, with no change to existing
behaviour.

**Validates: Requirements 3.1**

---

## Fix Implementation

### Bug 1 — Call GraphBuilder in the index endpoint

**File:** `backend/routers/repositories.py`

**Function:** `index_repository` (and `reindex_repository` via its tail call to `index_repository`)

**Specific Changes:**

1. Add imports at the top of the file:
   ```python
   from analyzer.graph.builder import build_repository_graph
   from analyzer.graph.schema import GraphSchema
   ```

2. After `stats = pipeline.run(repository_id=repository_id, repo_files=repo_files)`,
   add the graph build block:
   ```python
   # Build Neo4j graph (only if Qdrant step did not hard-fail)
   if stats.status != "failed":
       try:
           GraphSchema(retriever._client).apply()
           repo_name = container_path.rstrip("/").split("/")[-1] or repository_id
           graph_stats = build_repository_graph(
               repository_files=repo_files,
               repository_name=repo_name,
               client=retriever._client,
               repository_id=repository_id,
           )
           stats.graph_nodes_created = (
               graph_stats.files_processed
               + graph_stats.classes
               + graph_stats.functions
               + graph_stats.methods
           )
           stats.graph_relationships_created = (
               graph_stats.calls_resolved
               + graph_stats.inheritance_relationships
           )
       except Exception as exc:
           logger.error("GraphBuilder failed for %s: %s", repository_id, exc)
           stats.errors.append(f"Graph build failed: {exc}")
           if stats.status == "completed":
               stats.status = "partial"
   ```

3. Populate `files_discovered` and `files_failed` (see Bug 6 fix below) before the
   `pipeline.run()` call, so all stats fields are set when they flow into `_STATUS_STORE`.

**Why the endpoint and not the pipeline:** `IndexingPipeline` has no reference to a
`Neo4jClient` and its contract explicitly restricts it to Qdrant. Adding Neo4j calls to the
pipeline would break its design, require a new constructor parameter, and invalidate its
existing tests. The index endpoint already holds `retriever._client`.

---

### Bug 2 — Fix semanticSearch HTTP method and endpoint

**File:** `frontend/src/services/api.js`

**Function:** `semanticSearch`

**Specific Change:** Replace the `POST` body call with a `GET` query-params call:

```javascript
export const semanticSearch = async (query, limit = 10, depth = 1, repositoryId = null) => {
  const params = { q: query, limit, depth };
  if (repositoryId) {
    params.repository_id = repositoryId;
  }
  const response = await apiClient.get('/search/semantic', { params });
  return response.data;
};
```

The backend route signature is `GET /search/semantic?q=...&limit=...&repository_id=...&depth=...`
as defined in `backend/routers/retrieval.py`.

---

### Bug 3 — Fix SemanticSearch.jsx response field name

**File:** `frontend/src/pages/SemanticSearch.jsx`

**Specific Change:** On the line that sets results:

```javascript
// Before
setResults(response.results || []);

// After
setResults(response.items || []);
```

`SemanticSearchListResponse` (in `backend/schemas/semantic.py`) exposes `items`, not `results`.

---

### Bug 4 — Fix ComplexityVisualization.jsx response field name

**File:** `frontend/src/pages/ComplexityVisualization.jsx`

**Specific Change:**

```javascript
// Before
const entities = response.data.entities || [];

// After
const entities = response.data.items || [];
```

`EntityListResponse` (in `backend/schemas/graph.py`) exposes `items`, not `entities`.

---

### Bug 5 — Fix GraphRetriever.list_repositories to use execute_read

**File:** `analyzer/retrieval/graph_retriever.py`

**Function:** `list_repositories`

**Specific Change:**

```python
# Before
rows = self._client.execute_query(query, {})

# After
rows = self._client.execute_read(query, {})
```

This makes `list_repositories` consistent with every other method in the class and honours
the read-only facade contract stated in the module docstring.

---

### Bug 6 — Log and count parse failures in the index endpoint

**File:** `backend/routers/repositories.py`

**Function:** `index_repository`

**Specific Changes:**

1. Before the file-parsing loop, initialise counters:
   ```python
   files_discovered = len(manifest.supported_files)
   files_failed = 0
   ```

2. Replace the bare except:
   ```python
   # Before
   except Exception:
       pass  # skip unparseable files silently

   # After
   except Exception as exc:
       logger.warning("Failed to parse %s: %s", fm.absolute_path, exc)
       files_failed += 1
   ```

3. After the loop, assign to stats before `pipeline.run()`:
   ```python
   stats_pre = {"files_discovered": files_discovered, "files_failed": files_failed}
   ```
   Then after `pipeline.run()` returns the `stats` object:
   ```python
   stats.files_discovered = files_discovered
   stats.files_failed = files_failed
   ```

---

### Bug 7 — Add graph metrics and discovery/failure counts to IndexingStats and IndexStatistics

**File:** `analyzer/pipeline/indexing_pipeline.py`

**Class:** `IndexingStats`

**Specific Change:** Add four new fields with defaults of 0:

```python
@dataclass
class IndexingStats:
    repository_id: str
    files_discovered: int = 0          # NEW: raw count from scan_repository
    files_processed: int = 0
    files_failed: int = 0              # NEW: parse failures
    chunks_created: int = 0
    chunks_indexed: int = 0
    embedding_batches: int = 0
    graph_nodes_created: int = 0       # NEW: File + Class + Function + Method
    graph_relationships_created: int = 0  # NEW: CALLS + INHERITS
    status: str = "completed"
    errors: List[str] = field(default_factory=list)
```

**File:** `backend/schemas/indexing.py`

**Class:** `IndexStatistics` and its `from_indexing_stats` factory

**Specific Change:** Mirror the four new fields:

```python
class IndexStatistics(BaseModel):
    repository_id: str
    files_discovered: int = 0
    files_processed: int = 0
    files_failed: int = 0
    chunks_created: int = 0
    chunks_indexed: int = 0
    embedding_batches: int = 0
    graph_nodes_created: int = 0
    graph_relationships_created: int = 0
    status: str = "completed"
    errors: List[str] = []

    @classmethod
    def from_indexing_stats(cls, stats) -> "IndexStatistics":
        return cls(
            repository_id=stats.repository_id,
            files_discovered=stats.files_discovered,
            files_processed=stats.files_processed,
            files_failed=stats.files_failed,
            chunks_created=stats.chunks_created,
            chunks_indexed=stats.chunks_indexed,
            embedding_batches=stats.embedding_batches,
            graph_nodes_created=stats.graph_nodes_created,
            graph_relationships_created=stats.graph_relationships_created,
            status=stats.status,
            errors=stats.errors,
        )
```

All existing fields keep their positions and defaults, so existing API consumers reading
only the original fields are unaffected.

---

### Bug 8 — Return HTTP 422 for paths outside the Docker volume mount

**File:** `backend/utils/path_utils.py`

**Specific Change:** Add a helper that returns `True` when a path is outside the mounted
volume:

```python
def is_outside_container_mount(path: str) -> bool:
    """Return True when path cannot be reached inside the Docker container."""
    # Already a valid container path
    if path.startswith('/projects/'):
        return False
    # Recognised Windows path under C:\projects
    if re.match(r'^[A-Za-z]:[/\\]projects[/\\]', path, re.IGNORECASE):
        return False
    return True
```

**File:** `backend/routers/repositories.py`

**Function:** `index_repository`

**Specific Change:** After calling `translate_to_container_path`, add the guard:

```python
from backend.utils.path_utils import translate_to_container_path, is_outside_container_mount

container_path = translate_to_container_path(body.repository_path)

if is_outside_container_mount(body.repository_path):
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=(
            f"Path '{body.repository_path}' is not reachable inside the Docker container. "
            "Only paths under C:\\projects\\ are volume-mounted as /projects/. "
            "Move the repository to C:\\projects\\<repo-name> or update the Docker "
            "volume mount in docker-compose.yml to include your path."
        ),
    )
```

This check fires before `scan_repository`, replacing a cryptic OS-level error with a clear,
actionable HTTP 422.

---

## Testing Strategy

### Validation Approach

Testing follows two phases: first run exploratory tests on the **unfixed** code to confirm the
bugs manifest as described (counterexample discovery), then run fix-checking and preservation
tests on the **fixed** code to confirm correctness and no regressions.

---

### Exploratory Bug Condition Checking

**Goal:** Confirm each bug is reproducible before any fix is applied.

**Test Cases:**

1. **Neo4j remains empty after index (Bug 1)**: Call `index_repository` with a valid Python
   repo, then query `list_entities(repository_id)`. Assert `len(items) == 0`. Expected:
   assertion holds on unfixed code, demonstrating the bug.

2. **Semantic search returns 404 (Bug 2)**: Call `semanticSearch("test")` from the frontend
   (or simulate the `POST /retrieval/semantic` request). Assert HTTP status 404.

3. **Semantic search returns 0 results even on 200 (Bug 3)**: Simulate a correct
   `GET /search/semantic?q=test` response body `{"query":"test","items":[{...}],"count":1}`.
   Assert `response.results` is `undefined`, so `setResults` receives `[]`.

4. **Complexity heat map entities undefined (Bug 4)**: Simulate `GET /graph/entities`
   response body `{"items":[{...}],"count":1}`. Assert `response.data.entities` is
   `undefined`, so `complexItems` is computed from `[]`.

5. **list_repositories uses write transaction (Bug 5)**: Inspect `list_repositories` source
   and assert `execute_query` is called (will fail after fix).

6. **Parse failures are silent (Bug 6)**: Pass a deliberately malformed file through the
   parsing loop. Assert no `WARNING` log is emitted and `files_failed` is not incremented.

7. **IndexingStats missing fields (Bug 7)**: Assert `hasattr(IndexingStats(...), 'graph_nodes_created')` is `False` on unfixed code.

8. **Out-of-mount path reaches scan_repository (Bug 8)**: Call `index_repository` with
   `repository_path = "C:\\Users\\test\\repo"`. Assert `scan_repository` is called (raises
   `RepositoryScanError`) rather than returning HTTP 422 with a helpful message.

**Expected Counterexamples:**
- Neo4j query returns empty after a successful Qdrant index.
- Frontend network tab shows `POST 404` for semantic search.
- `response.results` and `response.data.entities` are both `undefined`.
- Logger mock shows no `WARNING` calls for parse failures.

---

### Fix Checking

**Goal:** For every bug condition, verify the fixed code produces the correct output.

```
FOR ALL input WHERE isBugCondition_N(input) DO
  result := fixed_code(input)
  ASSERT property_N(result)
END FOR
```

**Specific assertions after each fix:**

1. After indexing with the GraphBuilder call added: `len(list_entities(repo_id)) > 0`.
2. After `semanticSearch` fix: network request is `GET /search/semantic?q=...`.
3. After `response.items` fix: `setResults` receives the non-empty items array.
4. After `response.data.items` fix: `complexItems` has length > 0 for a populated repo.
5. After `execute_read` fix: `list_repositories` invokes `execute_read`, not `execute_query`.
6. After parse-failure fix: logger mock records a `WARNING` and `files_failed == 1`.
7. After `IndexingStats` field additions: all four new fields exist with value 0 by default.
8. After path guard: `POST` with `C:\Users\...` path returns 422 before `scan_repository` is called.

---

### Preservation Checking

**Goal:** For inputs where the bug condition does NOT hold, fixed code behaviour is identical
to the original.

```
FOR ALL input WHERE NOT isBugCondition_N(input) DO
  ASSERT original_behaviour(input) == fixed_behaviour(input)
END FOR
```

**Key preservation tests:**

1. **C:\projects path still works**: `repository_path = "C:\\projects\\myrepo"` continues to
   translate to `/projects/myrepo` and complete indexing without HTTP 422.
2. **Qdrant pipeline unchanged**: `IndexingPipeline.run()` still calls `ensure_collection`,
   `delete_by_repository`, `embed_batch`, `upsert_batch` with the same arguments.
3. **Embedding batch failure still partial**: A single `EmbeddingError` in one batch still
   results in `status="partial"` and the other batches still complete.
4. **GET /repositories/ still returns repos**: After `execute_read` fix, `list_repositories`
   still returns all Repository nodes.
5. **GET /search/entities unaffected**: The entity name search endpoint is untouched; its
   response schema and field names are unchanged.
6. **IndexStatistics existing fields unchanged**: `files_processed`, `chunks_created`,
   `chunks_indexed`, `embedding_batches`, `status`, `errors` are still present and correctly
   populated in all existing call paths.
7. **SemanticSearch rendering unchanged**: After the `response.items` fix, the result card
   rendering logic (entity type badge, score, file path, snippet) is unchanged.
8. **Complexity scoring and colour logic unchanged**: After the `response.data.items` fix,
   the weighted score formula and `getComplexityColor` thresholds are unchanged.

---

### Unit Tests

**New file:** `tests/unit/test_backend/test_repositories_index.py`

- `test_graph_builder_called_after_pipeline_run`: mock `build_repository_graph`, call
  `index_repository`, assert it was called once with the correct `repository_id` and
  `repo_files`.
- `test_graph_stats_reflected_in_response`: mock `build_repository_graph` returning a
  `GraphStats` with known counts, assert `IndexResponse.statistics.graph_nodes_created`
  equals the sum of files + classes + functions + methods.
- `test_parse_failure_logged_and_counted`: pass a file that raises during extraction,
  assert `WARNING` is logged and `statistics.files_failed == 1`.
- `test_out_of_mount_path_returns_422`: call with `"C:\\Users\\x\\repo"`, assert HTTP 422
  and that `scan_repository` is never called.
- `test_projects_path_not_rejected`: call with `"C:\\projects\\myrepo"`, assert no 422.
- `test_list_repositories_uses_execute_read`: assert `execute_read` is called and
  `execute_query` is not called in `list_repositories`.

**New file:** `tests/unit/test_backend/test_path_utils.py`

- `test_cprojects_path_translates`: `"C:\\projects\\foo"` → `"/projects/foo"`.
- `test_unix_projects_path_passthrough`: `"/projects/foo"` → `"/projects/foo"`.
- `test_other_windows_path_outside_mount`: `"C:\\Users\\x"` → `is_outside_container_mount` returns `True`.
- `test_cprojects_not_outside_mount`: `"C:\\projects\\foo"` → `is_outside_container_mount` returns `False`.

---

### Property-Based Tests

**New file:** `tests/integration/test_e2e_indexing.py`

- **Property: every scanned Python file appears as a File node** — for any sample repo,
  after indexing, `len(list_entities_for_repo)` equals the number of successfully parsed
  files.
- **Property: idempotency** — running the index endpoint twice produces the same Neo4j
  node count as running it once (MERGE semantics).
- **Property: files_discovered ≥ files_processed** — for any mix of valid and invalid files,
  `statistics.files_discovered >= statistics.files_processed` always holds.
- **Property: graph_nodes_created > 0 for non-empty repos** — for any repo containing at
  least one parseable Python or Java file, `graph_nodes_created > 0` after indexing.

---

### Integration Tests

**New file:** `tests/integration/test_e2e_indexing.py` (continued)

- **Full indexing round-trip**: index `tests/fixtures/sample_repo/` → assert Qdrant has
  chunks, assert Neo4j has File nodes for `main.py`, `utils.py`, `models.py`, `services.py`,
  assert at least one Class node for `models.py`.
- **Semantic search end-to-end**: after indexing, call `GET /search/semantic?q=calculate`
  and assert `response.items` is non-empty.
- **Entity list end-to-end**: call `GET /graph/entities?repository_id=<id>` and assert
  `response.items` is non-empty and contains the class defined in `models.py`.
- **Reindex idempotency**: call `POST /repositories/{id}/reindex` twice; assert the second
  response has the same `graph_nodes_created` as the first.

**Test fixture:** `tests/fixtures/sample_repo/`

- `main.py`: imports `utils` and `services`, calls `utils.calculate()` and `services.run()`.
- `utils.py`: module-level functions `calculate(x, y)` and `format_result(value)`.
- `models.py`: class `BaseModel` with methods `validate()` and `save()`; class
  `UserModel(BaseModel)` with method `authenticate()` that calls `self.validate()`.
- `services.py`: function `run(model)` that calls `model.save()`.
