# Implementation Plan

- [x] 1. Write bug condition exploration tests (BEFORE implementing any fix)
  - **Property 1: Bug Condition** - Ten-Bug Suite: Neo4j Empty, 404 Semantic Search, Field Mismatches, Write Transaction, Silent Failures, Missing Stats, Path Not Rejected
  - **CRITICAL**: These tests MUST FAIL on unfixed code — failure confirms each bug exists
  - **DO NOT attempt to fix the test or the code when they fail**
  - **NOTE**: These tests encode expected behavior — they will validate each fix once it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate each bug exists
  - **Scoped PBT Approach**: Each property is scoped to the concrete failing case for reproducibility
  - Bug 1 — after `pipeline.run()` completes, assert `retriever.list_all_entities(repository_id)` returns an empty list (no Neo4j nodes written); expected: list is empty on unfixed code
  - Bug 2 — inspect `semanticSearch` source; assert the request is `POST` to `/retrieval/semantic`; expected: method is POST and path is /retrieval/semantic on unfixed code
  - Bug 3 — simulate a `GET /search/semantic` response `{"query":"q","items":[{...}],"count":1}`; assert `response.results` is `undefined`; expected: undefined on unfixed code
  - Bug 4 — simulate a `GET /graph/entities` response `{"items":[{...}],"count":1}`; assert `response.data.entities` is `undefined`; expected: undefined on unfixed code
  - Bug 5 — inspect `list_repositories` source; assert `execute_query` is called and `execute_read` is not; expected: execute_query on unfixed code
  - Bug 6 — pass a deliberately malformed `.py` file through the parse loop; assert no `WARNING` log is emitted and `files_failed` is not incremented; expected: silent on unfixed code
  - Bug 7 — assert `hasattr(IndexingStats(repository_id="r"), "graph_nodes_created")` is `False`; expected: attribute missing on unfixed code
  - Bug 8 — call `index_repository` with `repository_path = "C:\\Users\\test\\repo"`; assert `scan_repository` is reached (raises `RepositoryScanError`) rather than returning HTTP 422; expected: reaches scan on unfixed code
  - Run all tests on UNFIXED code
  - **EXPECTED OUTCOME**: All tests FAIL (this is correct — it proves the bugs exist)
  - Document counterexamples found to understand each root cause
  - Mark task complete when tests are written, run, and all failures are documented
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10_

- [x] 2. Write preservation property tests (BEFORE implementing any fix)
  - **Property 2: Preservation** - Existing Qdrant Pipeline, C:\\projects\\ Path Translation, Idempotency, Status Endpoint, Entity Search, and IndexStatistics Fields
  - **IMPORTANT**: Follow observation-first methodology — observe behavior on UNFIXED code first
  - Observe: `IndexingPipeline.run()` calls `ensure_collection`, `delete_by_repository`, `embed_batch`, `upsert_batch` in that order on valid input
  - Observe: `translate_to_container_path("C:\\projects\\myrepo")` returns `"/projects/myrepo"`
  - Observe: `GET /repositories/{id}/index/status` returns 200 with `last_indexed_at: null` for unindexed repos
  - Observe: `GET /search/entities?q=<query>` returns a `SearchResultListResponse` with `items` field
  - Observe: `IndexStatistics.from_indexing_stats(stats)` produces an object with `files_processed`, `chunks_created`, `chunks_indexed`, `embedding_batches`, `status`, `errors`
  - Observe: a single `EmbeddingError` in one batch results in `status="partial"` and other batches still complete
  - Write property-based tests: for all valid repos under `/projects/`, the pipeline calls the four Qdrant methods exactly once each per run
  - Write property-based tests: for any `C:\\projects\\` path, `translate_to_container_path` returns a path starting with `/projects/`; for any `/projects/` path, it passes through unchanged
  - Write property-based tests: `files_discovered >= files_processed` for any mix of valid and invalid files (once fields exist)
  - Verify all preservation tests PASS on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and all pass on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10_

- [x] 3. Extend IndexingStats with four new fields

  - [x] 3.1 Add new fields to `IndexingStats` dataclass in `analyzer/pipeline/indexing_pipeline.py`
    - Add `files_discovered: int = 0` after `repository_id`
    - Add `files_failed: int = 0` after `files_processed`
    - Add `graph_nodes_created: int = 0` after `embedding_batches`
    - Add `graph_relationships_created: int = 0` after `graph_nodes_created`
    - Keep all existing fields (`files_processed`, `chunks_created`, `chunks_indexed`, `embedding_batches`, `status`, `errors`) in their current positions with their current defaults
    - No changes to pipeline logic — only the dataclass definition changes
    - _Bug_Condition: isBugCondition_7(stats) — stats.graph_nodes_created IS missing_
    - _Expected_Behavior: IndexingStats has all four new fields with default value 0_
    - _Preservation: all existing fields remain at their current positions and defaults_
    - _Requirements: 2.8, 2.9, 3.2_

  - [x] 3.2 Mirror the four new fields in `IndexStatistics` Pydantic model in `backend/schemas/indexing.py`
    - Add `files_discovered: int = 0` after `repository_id`
    - Add `files_failed: int = 0` after `files_processed`
    - Add `graph_nodes_created: int = 0` after `embedding_batches`
    - Add `graph_relationships_created: int = 0` after `graph_nodes_created`
    - Update `from_indexing_stats` factory to map all four new fields from the `stats` object
    - All existing fields (`files_processed`, `chunks_created`, `chunks_indexed`, `embedding_batches`, `status`, `errors`) keep their positions, defaults, and factory mappings
    - _Bug_Condition: isBugCondition_7(stats) — IndexStatistics missing graph/discovery fields_
    - _Expected_Behavior: IndexStatistics serialises all four new fields with accurate counts_
    - _Preservation: existing API consumers reading only original fields are unaffected_
    - _Requirements: 2.8, 2.9, 3.2_

  - [x] 3.3 Verify bug condition exploration test for Bug 7 now passes
    - **Property 1: Expected Behavior** - IndexingStats Has All Four New Fields
    - **IMPORTANT**: Re-run the SAME test from task 1 — do NOT write a new test
    - Run `assert hasattr(IndexingStats(repository_id="r"), "graph_nodes_created")` → must now be `True`
    - Run `assert hasattr(IndexingStats(repository_id="r"), "graph_relationships_created")` → must now be `True`
    - Run `assert hasattr(IndexingStats(repository_id="r"), "files_discovered")` → must now be `True`
    - Run `assert hasattr(IndexingStats(repository_id="r"), "files_failed")` → must now be `True`
    - **EXPECTED OUTCOME**: Test PASSES (confirms Bug 7 is fixed)
    - _Requirements: 2.8, 2.9_

  - [x] 3.4 Verify preservation tests still pass after step 3
    - **Property 2: Preservation** - Existing Fields Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 4. Add `is_outside_container_mount` helper to `backend/utils/path_utils.py`

  - [x] 4.1 Implement `is_outside_container_mount(path: str) -> bool` in `backend/utils/path_utils.py`
    - Return `False` if path starts with `/projects/` (already a valid container path)
    - Return `False` if path matches `^[A-Za-z]:[/\\]projects[/\\]` (case-insensitive) — i.e., any drive letter followed by `projects`
    - Return `True` for all other inputs — these cannot be reached inside the container
    - Use `re.match` with `re.IGNORECASE` consistent with the existing `windows_pattern` in the same file
    - _Bug_Condition: isBugCondition_8(path) — path does not start with C:\\projects\\ or /projects/_
    - _Expected_Behavior: is_outside_container_mount returns True for out-of-mount paths, False for valid paths_
    - _Preservation: translate_to_container_path behavior is completely unchanged_
    - _Requirements: 2.10, 3.1_

  - [x] 4.2 Verify bug condition exploration test for Bug 8 path guard now passes (partial — endpoint guard comes in task 5)
    - **Property 1: Expected Behavior** - is_outside_container_mount Returns Correct Values
    - Re-run the same unit assertions from task 1 that inspect `is_outside_container_mount`
    - Assert `is_outside_container_mount("C:\\Users\\hp\\OneDrive\\repo")` is `True`
    - Assert `is_outside_container_mount("C:\\projects\\myrepo")` is `False`
    - Assert `is_outside_container_mount("/projects/myrepo")` is `False`
    - **EXPECTED OUTCOME**: Tests PASS
    - _Requirements: 2.10, 3.1_

  - [x] 4.3 Verify preservation tests still pass after step 4
    - **Property 2: Preservation** - translate_to_container_path Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 5. Fix the `repositories.py` index endpoint (Bugs 1, 6, 8 — backend)

  - [x] 5.1 Add imports for `build_repository_graph`, `GraphSchema`, `is_outside_container_mount`, and `logger` to `backend/routers/repositories.py`
    - Add `from analyzer.graph.builder import build_repository_graph`
    - Add `from analyzer.graph.schema import GraphSchema`
    - Add `is_outside_container_mount` to the existing `from backend.utils.path_utils import ...` import
    - Add `import logging` and `logger = logging.getLogger(__name__)` at module level (if not already present)
    - _Requirements: 2.1, 2.2, 2.7, 2.10_

  - [x] 5.2 Add HTTP 422 guard for out-of-mount paths (Bug 8)
    - Immediately after `container_path = translate_to_container_path(body.repository_path)` in `index_repository`, add:
      ```python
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
    - This check fires BEFORE `scan_repository` is called
    - _Bug_Condition: isBugCondition_8(path) — path not under C:\\projects\\ or /projects/_
    - _Expected_Behavior: HTTP 422 returned with actionable message before scan_repository is called_
    - _Preservation: C:\\projects\\ paths continue to translate and succeed normally_
    - _Requirements: 2.10, 3.1_

  - [x] 5.3 Replace silent parse failure with logging and counter (Bug 6)
    - Before the `for fm in manifest.supported_files:` loop, initialise:
      ```python
      files_discovered = len(manifest.supported_files)
      files_failed = 0
      ```
    - Replace the bare `except Exception: pass` inside the loop with:
      ```python
      except Exception as exc:
          logger.warning("Failed to parse %s: %s", fm.absolute_path, exc)
          files_failed += 1
      ```
    - _Bug_Condition: isBugCondition_6(exception) — exception caught with no log and no counter_
    - _Expected_Behavior: WARNING log emitted with file path and exception; files_failed incremented_
    - _Preservation: parse loop continues processing remaining files; pipeline.run() call is unchanged_
    - _Requirements: 2.7, 2.9_

  - [x] 5.4 Assign discovery/failure counts to stats after `pipeline.run()` returns (Bug 7 — endpoint side)
    - After `stats = pipeline.run(...)`, add:
      ```python
      stats.files_discovered = files_discovered
      stats.files_failed = files_failed
      ```
    - _Bug_Condition: isBugCondition_7(stats) — files_discovered and files_failed missing from response_
    - _Expected_Behavior: IndexResponse.statistics.files_discovered equals len(manifest.supported_files)_
    - _Preservation: files_processed and all other existing stats fields are unchanged_
    - _Requirements: 2.9, 3.2_

  - [x] 5.5 Call `build_repository_graph` after `pipeline.run()` (Bug 1)
    - After `stats.files_discovered = files_discovered` and `stats.files_failed = files_failed`, add the graph build block:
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
    - _Bug_Condition: isBugCondition_1(call) — build_repository_graph IS NOT called after pipeline.run()_
    - _Expected_Behavior: Neo4j contains File/Class/Function/Method nodes after indexing_
    - _Preservation: IndexingPipeline.run() Qdrant logic is completely unchanged; graph step wraps it additively_
    - _Requirements: 2.1, 2.2, 3.2_

  - [x] 5.6 Verify bug condition exploration tests for Bugs 1, 6, 8 now pass
    - **Property 1: Expected Behavior** - GraphBuilder Called, Parse Failures Logged, Out-of-Mount Rejected
    - **IMPORTANT**: Re-run the SAME tests from task 1 — do NOT write new tests
    - Bug 1: assert `len(retriever.list_all_entities(repo_id)) > 0` after indexing
    - Bug 6: assert logger mock records a `WARNING` and `files_failed == 1` for a malformed file
    - Bug 8: assert `POST` with `C:\\Users\\...` path returns HTTP 422 and `scan_repository` is never called
    - **EXPECTED OUTCOME**: Tests PASS (confirms Bugs 1, 6, 8 are fixed)
    - _Requirements: 2.1, 2.7, 2.10_

  - [x] 5.7 Verify preservation tests still pass after step 5
    - **Property 2: Preservation** - C:\\projects\\ Paths Work, Qdrant Pipeline Unchanged, Idempotency
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 6. Fix `GraphRetriever.list_repositories` to use `execute_read` (Bug 5)

  - [x] 6.1 Change `execute_query` to `execute_read` in `list_repositories` in `analyzer/retrieval/graph_retriever.py`
    - Locate the line `rows = self._client.execute_query(query, {})` inside `list_repositories`
    - Replace with `rows = self._client.execute_read(query, {})`
    - No other changes to the method — query string, parameters, and return mapping are unchanged
    - _Bug_Condition: isBugCondition_5(method_call) — execute_query used instead of execute_read_
    - _Expected_Behavior: list_repositories uses execute_read, consistent with all other methods_
    - _Preservation: list_repositories still returns all Repository nodes; GET /repositories/ behavior is unchanged_
    - _Requirements: 2.6, 3.4_

  - [x] 6.2 Verify bug condition exploration test for Bug 5 now passes
    - **Property 1: Expected Behavior** - list_repositories Uses execute_read
    - **IMPORTANT**: Re-run the SAME test from task 1 — do NOT write a new test
    - Inspect `list_repositories` source; assert `execute_read` is called and `execute_query` is not
    - **EXPECTED OUTCOME**: Test PASSES (confirms Bug 5 is fixed)
    - _Requirements: 2.6_

  - [x] 6.3 Verify preservation tests still pass after step 6
    - **Property 2: Preservation** - list_repositories Still Returns Repos
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 7. Fix `semanticSearch` in `frontend/src/services/api.js` (Bug 2)

  - [x] 7.1 Replace `POST /retrieval/semantic` with `GET /search/semantic?q=...` in `semanticSearch`
    - Replace the entire `semanticSearch` function body with:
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
    - The function signature (`query`, `limit`, `depth`, `repositoryId`) is unchanged
    - _Bug_Condition: isBugCondition_2(request) — method=POST and path=/retrieval/semantic_
    - _Expected_Behavior: GET /search/semantic?q=...&limit=...&depth=... sent; response.data returned_
    - _Preservation: all other api.js functions (searchEntities, listEntities, etc.) are untouched_
    - _Requirements: 2.3_

  - [x] 7.2 Verify bug condition exploration test for Bug 2 now passes
    - **Property 1: Expected Behavior** - semanticSearch Sends GET to /search/semantic
    - **IMPORTANT**: Re-run the SAME test from task 1 — do NOT write a new test
    - Assert request method is `GET` and URL is `/search/semantic`
    - Assert `q`, `limit`, `depth` appear as query parameters
    - **EXPECTED OUTCOME**: Test PASSES (confirms Bug 2 is fixed)
    - _Requirements: 2.3_

  - [x] 7.3 Verify preservation tests still pass after step 7
    - **Property 2: Preservation** - Other api.js Functions Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 8. Fix `SemanticSearch.jsx` response field name (Bug 3)

  - [x] 8.1 Change `response.results` to `response.items` in `SemanticSearch.jsx`
    - Locate the line `setResults(response.results || []);` in `handleSearch`
    - Replace with `setResults(response.items || []);`
    - No other changes to the component — rendering logic, error handling, loading state are all unchanged
    - _Bug_Condition: isBugCondition_3(response) — response.results is undefined; response.items is defined_
    - _Expected_Behavior: setResults receives the actual items array from SemanticSearchListResponse_
    - _Preservation: result card rendering (entity_type badge, score, file_path, snippet) is unchanged_
    - _Requirements: 2.4, 3.9_

  - [x] 8.2 Verify bug condition exploration test for Bug 3 now passes
    - **Property 1: Expected Behavior** - SemanticSearch.jsx Reads response.items
    - **IMPORTANT**: Re-run the SAME test from task 1 — do NOT write a new test
    - Simulate `GET /search/semantic` response `{"query":"q","items":[{...}],"count":1}`; assert `setResults` receives the non-empty array
    - **EXPECTED OUTCOME**: Test PASSES (confirms Bug 3 is fixed)
    - _Requirements: 2.4_

  - [x] 8.3 Verify preservation tests still pass after step 8
    - **Property 2: Preservation** - Rendering Logic Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 9. Fix `ComplexityVisualization.jsx` response field name (Bug 4)

  - [x] 9.1 Change `response.data.entities` to `response.data.items` in `ComplexityVisualization.jsx`
    - Locate the line `const entities = response.data.entities || [];` in `fetchComplexityData`
    - Replace with `const entities = response.data.items || [];`
    - No other changes — filter, scoring formula (`callsCount * 2 + paramsCount + Math.floor(linesCount / 10)`), `getComplexityColor`, `getComplexityLabel`, sort, and slice are all unchanged
    - _Bug_Condition: isBugCondition_4(response) — response.data.entities is undefined; response.data.items is defined_
    - _Expected_Behavior: entities array is correctly extracted from EntityListResponse; complexItems computed from real data_
    - _Preservation: weighted score formula, color thresholds, sort order, and slice(0, 50) are unchanged_
    - _Requirements: 2.5, 3.9_

  - [x] 9.2 Verify bug condition exploration test for Bug 4 now passes
    - **Property 1: Expected Behavior** - ComplexityVisualization.jsx Reads response.data.items
    - **IMPORTANT**: Re-run the SAME test from task 1 — do NOT write a new test
    - Simulate `GET /graph/entities` response `{"items":[{...}],"count":1}`; assert `complexItems` has length > 0
    - **EXPECTED OUTCOME**: Test PASSES (confirms Bug 4 is fixed)
    - _Requirements: 2.5_

  - [x] 9.3 Verify preservation tests still pass after step 9
    - **Property 2: Preservation** - Complexity Scoring and Color Logic Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 10. Create sample fixture repository for integration tests

  - [x] 10.1 Create `tests/fixtures/sample_repo/main.py`
    - Module that imports from `utils` and `services`
    - Contains a `main()` function that calls `utils.calculate(2, 3)` and `services.run(model)`
    - _Requirements: (test infrastructure)_

  - [x] 10.2 Create `tests/fixtures/sample_repo/utils.py`
    - Module-level functions `calculate(x, y)` returning `x + y` and `format_result(value)` returning a string
    - _Requirements: (test infrastructure)_

  - [x] 10.3 Create `tests/fixtures/sample_repo/models.py`
    - Class `BaseModel` with methods `validate(self)` and `save(self)`
    - Class `UserModel(BaseModel)` with method `authenticate(self)` that calls `self.validate()`
    - _Requirements: (test infrastructure)_

  - [x] 10.4 Create `tests/fixtures/sample_repo/services.py`
    - Function `run(model)` that calls `model.save()`
    - _Requirements: (test infrastructure)_

- [x] 11. Write unit tests for backend fixes

  - [x] 11.1 Create `tests/unit/test_backend/test_repositories_index.py`
    - `test_graph_builder_called_after_pipeline_run`: mock `build_repository_graph`; call `index_repository`; assert it was called once with correct `repository_id` and `repo_files`
    - `test_graph_stats_reflected_in_response`: mock `build_repository_graph` returning `GraphStats` with known counts; assert `IndexResponse.statistics.graph_nodes_created` equals sum of files + classes + functions + methods
    - `test_parse_failure_logged_and_counted`: pass a file that raises during extraction; assert `WARNING` is logged and `statistics.files_failed == 1`
    - `test_files_discovered_in_response`: assert `statistics.files_discovered` equals total supported file count from the manifest
    - `test_out_of_mount_path_returns_422`: call with `"C:\\Users\\x\\repo"`; assert HTTP 422 and `scan_repository` is never called
    - `test_projects_path_not_rejected`: call with `"C:\\projects\\myrepo"`; assert no 422 is raised
    - `test_list_repositories_uses_execute_read`: assert `execute_read` is called and `execute_query` is not in `list_repositories`
    - All tests use mocks only — no live Neo4j or Qdrant required
    - _Requirements: 2.1, 2.2, 2.7, 2.9, 2.10, 3.1_

  - [x] 11.2 Create `tests/unit/test_backend/test_path_utils_extended.py`
    - `test_cprojects_path_translates`: `"C:\\projects\\foo"` → `"/projects/foo"`
    - `test_unix_projects_path_passthrough`: `"/projects/foo"` → `"/projects/foo"` (unchanged)
    - `test_other_windows_path_outside_mount`: `"C:\\Users\\x"` → `is_outside_container_mount` returns `True`
    - `test_cprojects_not_outside_mount`: `"C:\\projects\\foo"` → `is_outside_container_mount` returns `False`
    - `test_unix_projects_not_outside_mount`: `"/projects/foo"` → `is_outside_container_mount` returns `False`
    - `test_onedrive_path_outside_mount`: `"C:\\Users\\hp\\OneDrive\\Dokumen\\LegacyLens"` → `is_outside_container_mount` returns `True`
    - _Requirements: 2.10, 3.1, 3.6_

- [x] 12. Write integration and property-based tests

  - [x] 12.1 Create `tests/integration/test_e2e_indexing.py` with skip markers for live services
    - Add skip helpers `_qdrant_available()`, `_neo4j_available()`, `_embedding_configured()` (same pattern as `test_indexing_pipeline_integration.py`)
    - Add `pytest.mark.skipif` decorators: `neo4j_only` (skips when Neo4j unreachable), `full_stack` (skips when Neo4j + Qdrant + key all needed)
    - **Property: every scanned Python file appears as a File node** — for any sample repo, after indexing, `len(list_all_entities(repo_id))` >= number of successfully parsed files; mark `neo4j_only`
    - **Property: idempotency** — running the index endpoint twice produces the same Neo4j node count as once (MERGE semantics); mark `neo4j_only`
    - **Property: files_discovered >= files_processed** — for any mix of valid and invalid files, `statistics.files_discovered >= statistics.files_processed` always holds; mark with no external deps (uses mocks)
    - **Property: graph_nodes_created > 0 for non-empty repos** — for any repo containing at least one parseable Python file, `graph_nodes_created > 0` after indexing; mark `neo4j_only`
    - Full indexing round-trip with `tests/fixtures/sample_repo/`: assert Qdrant has chunks; assert Neo4j has File nodes for all four fixture files; assert at least one Class node for `models.py`; mark `full_stack`
    - Semantic search end-to-end: after indexing, call `GET /search/semantic?q=calculate`; assert `response.items` is non-empty; mark `full_stack`
    - Entity list end-to-end: call `GET /graph/entities?repository_id=<id>`; assert `response.items` is non-empty and contains the class defined in `models.py`; mark `neo4j_only`
    - Reindex idempotency: call `POST /repositories/{id}/reindex` twice; assert second response has same `graph_nodes_created` as first; mark `neo4j_only`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.8, 2.9, 3.2, 3.3_

- [x] 13. Checkpoint — Ensure all tests pass
  - Run the full unit test suite: `pytest tests/unit/ -v`
  - Run integration tests (skips automatically when services not reachable): `pytest tests/integration/ -v`
  - Confirm all eight bug-condition exploration tests from task 1 now PASS
  - Confirm all preservation tests from task 2 still PASS
  - Confirm no existing tests were broken (check `test_indexing_pipeline_integration.py` and any other pre-existing test files)
  - Ensure all tests pass; ask the user if questions arise
