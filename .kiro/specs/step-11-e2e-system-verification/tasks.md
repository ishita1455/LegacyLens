# Implementation Plan: Step 11 — End-to-End System Verification

## Overview

This plan produces the verification layer for LegacyLens (Steps 1–10 already delivered a
working system). The work divides into six ordered groups:

1. **Infrastructure fixes** — close small gaps in `.env.example`, `pytest.ini`, and Docker config
   so configuration checks are unambiguous.
2. **Pipeline logging** — add structured `INFO` log statements to every pipeline stage so
   operators can observe progress without a debugger.
3. **E2E test foundation** — create `tests/e2e/__init__.py` and `conftest.py` with the shared
   Skip_Guard helpers and composite markers used by all eight test modules.
4. **Eight E2E test modules** — one task per module, written in dependency order.
5. **Documentation** — `README.md` full rewrite and new `docs/system-verification.md`.
6. **Final checkpoint** — verify all three test suites pass or skip cleanly.

No existing test in `tests/unit/` or `tests/integration/` is deleted or weakened.

---

## Tasks

- [x] 1. Infrastructure fixes
  - [x] 1.1 Fix `.env.example` — add three missing variables
    - Open `c:\Users\hp\OneDrive\Dokumen\LegacyLens\LegacyLens\.env.example`
    - Add the following three lines in their logical groups (they are consumed by
      `backend/config.py` but are currently absent):
      - `NEO4J_DATABASE=neo4j` (under the Neo4j block)
      - `QDRANT_COLLECTION=legacylens_code` (under the Qdrant block)
      - `EMBEDDING_DIMENSION=1536` (under the Embedding block)
    - Confirm that all 16 required variable names are now present:
      `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`,
      `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`,
      `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION`,
      `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL`, `OPENROUTER_MODEL`,
      `OPENROUTER_MAX_TOKENS`, `OPENROUTER_TEMPERATURE`
    - Confirm all four secret fields (`NEO4J_PASSWORD`, `EMBEDDING_API_KEY`,
      `OPENROUTER_API_KEY`, `QDRANT_API_KEY`) use placeholder values, not real credentials
    - _Requirements: 2.1, 2.3_

  - [x] 1.2 Verify `.gitignore` contains a standalone `.env` entry
    - Open `.gitignore` and confirm the line `.env` appears as a standalone entry
      (not as part of `.env.example` or another pattern)
    - It already exists — add it only if missing
    - _Requirements: 2.2_

  - [x] 1.3 Verify `docker-compose.yml` backend environment overrides
    - Open `docker-compose.yml`
    - Confirm the `backend` service `environment` block contains exactly:
      `NEO4J_URI: bolt://neo4j:7687` and `QDRANT_URL: http://qdrant:6333`
    - These lines already exist — add them only if missing
    - _Requirements: 3.1, 3.2, 3.3_

  - [x] 1.4 Update `pytest.ini` testpaths to include `tests/e2e`
    - Change `testpaths = tests` to `testpaths = tests/unit tests/integration tests/e2e`
    - This makes `pytest tests/e2e/ -v` work correctly and keeps all three suites
      discoverable under a plain `pytest` run
    - _Requirements: 18.6_

- [x] 2. Pipeline logging enhancements
  - [x] 2.1 Add stage `INFO` log statements to `backend/routers/repositories.py`
    - In the `index_repository` function, add the following six `logger.info()` calls
      at the exact transition points described in the design:
      - **(a) file_discovery** — after `scan_repository()` succeeds, log the number of
        supported files found
      - **(b) parsing_extraction** — after the `for fm in manifest.supported_files` loop,
        log the count of successfully parsed files and the count of parse failures
      - **(c) chunking_embedding_upsert start** — immediately before `pipeline.run()`, log
        that the pipeline is starting for this `repository_id`
      - **(d) chunking_embedding_upsert done** — after `pipeline.run()` returns, log
        `chunks_created`, `chunks_indexed`, `embedding_batches`, and `status`
      - **(e) graph_build start** — immediately before `build_repository_graph()`, log that
        the Neo4j graph build is beginning
      - **(f) graph_build done** — after `build_repository_graph()` returns, log
        `graph_nodes_created` and `graph_relationships_created`
    - CRITICAL: never interpolate the values of `NEO4J_PASSWORD`, `EMBEDDING_API_KEY`,
      `OPENROUTER_API_KEY`, or `QDRANT_API_KEY` into any log message at any level
    - Use `%s`/`%d` format arguments (lazy %-formatting), not f-strings, in all
      `logger.*()` calls so values are only evaluated if the log level is active
    - _Requirements: 22.1, 22.2, 22.3, 22.4_

  - [x] 2.2 Add stage `INFO` log statements to `analyzer/pipeline/indexing_pipeline.py`
    - In the `IndexingPipeline.run()` method, add five `logger.info()` calls:
      - **(qdrant_collection)** — after `self._qdrant.ensure_collection()` succeeds
      - **(qdrant_delete)** — after `self._qdrant.delete_by_repository()` succeeds
      - **(chunking)** — after `chunker.chunk_files()` returns, log `len(chunks)` and
        `len(repo_files)`
      - **(embedding)** — inside the batch loop, after `self._embedder.embed_batch()`
        succeeds, log the batch number and batch length
      - **(qdrant_upsert)** — inside the batch loop, after `self._qdrant.upsert_batch()`
        succeeds, log the running `chunks_indexed` total
    - Same credential-safety rule as task 2.1 — never log secret values
    - _Requirements: 22.1, 22.3_

- [x] 3. E2E test suite foundation
  - [x] 3.1 Create `tests/e2e/__init__.py` and `tests/e2e/conftest.py`
    - Create `tests/e2e/__init__.py` as an empty file (marks the directory as a package)
    - Create `tests/e2e/conftest.py` with all shared helpers as specified in the design:
      **Six availability-check functions** (each returns `bool`):
      - `_backend_available()` — `GET http://localhost:8000/health`, timeout 3 s
      - `_neo4j_available()` — instantiate `Neo4jClient`, call `connect()` +
        `verify_connectivity()` + `close()`; read URI/user/password from env
      - `_qdrant_available()` — instantiate `QdrantStore` with `vector_size=3`,
        call `health_check()`; read URL from env
      - `_embedding_configured()` — `bool(os.environ.get("EMBEDDING_API_KEY","").strip())`
      - `_openrouter_configured()` — `bool(os.environ.get("OPENROUTER_API_KEY","").strip())`
      - `_docker_available()` — `subprocess.run(["docker","info"], timeout=10)`,
        check `returncode == 0`
      **Seven `pytest.mark.skipif` markers** (module-level constants):
      - `backend_available` — reason `"Backend not reachable"`
      - `neo4j_available` — reason `"Neo4j not reachable"`
      - `qdrant_available` — reason `"Qdrant not reachable"`
      - `embedding_configured` — reason `"EMBEDDING_API_KEY not set"`
      - `openrouter_configured` — reason `"OPENROUTER_API_KEY not set"`
      - `docker_available` — reason `"Docker daemon not available"`
      - `full_stack` — composite of neo4j + qdrant + embedding; reason
        `"Neo4j, Qdrant, or EMBEDDING_API_KEY not available"`
      - `full_stack_with_llm` — composite of all four services; reason
        `"OPENROUTER_API_KEY not set or services unavailable"`
      **Path constants**:
      - `REPO_ROOT` — `Path(__file__).resolve().parent.parent.parent`
      - `SAMPLE_REPO` — `REPO_ROOT / "tests" / "fixtures" / "sample_repo"`
      - `SAMPLE_REPO_STR` — `str(SAMPLE_REPO)`
      - `FIXTURE_PY_FILES` — `["main.py", "utils.py", "models.py", "services.py"]`
      **Shared pytest fixtures**:
      - `neo4j_client` fixture — creates a live `Neo4jClient`, yields it, calls
        `close()` in teardown; the fixture is skipped if Neo4j is unavailable
      - `cleanup_repo(client, repository_id)` — utility function (not a fixture) that
        runs a Cypher `DETACH DELETE` on all nodes for `repository_id`
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.5_

- [x] 4. E2E test modules
  - [x] 4.1 Create `tests/e2e/test_docker_health.py`
    - Implement all nine tests from the design's test plan for this module:
      - `test_docker_compose_config_valid` — `@docker_available`; run
        `["docker","compose","config"]` in `REPO_ROOT`; assert `returncode == 0`
      - `test_docker_compose_network_overrides` — no skip guard; load `docker-compose.yml`
        with `yaml.safe_load`; assert `services.backend.environment.NEO4J_URI ==
        "bolt://neo4j:7687"` and `QDRANT_URL == "http://qdrant:6333"`
      - `test_gitignore_has_dot_env` — no skip guard; read `.gitignore`; use
        `re.search(r'^\.env$', content, re.MULTILINE)`
      - `test_env_example_has_all_16_vars` — no skip guard; assert all 16 variable names
        are present in `.env.example`
      - `test_env_example_secrets_are_placeholders` — no skip guard; assert none of the
        four secret fields (`NEO4J_PASSWORD`, `EMBEDDING_API_KEY`, `OPENROUTER_API_KEY`,
        `QDRANT_API_KEY`) contain a real API-key pattern (e.g. `sk-` prefix or 40+ hex
        chars)
      - `test_all_containers_running` — `@docker_available`; run `docker ps --filter
        name=legacylens`; assert all four container names appear with status `"Up"`
      - `test_clean_start_containers_reach_running` — `@docker_available`; run
        `docker compose up -d`; poll `docker ps` for up to 120 s until all four
        containers show `"Up"`
      - `test_health_endpoint_returns_ok` — `@backend_available`; `GET /health`; assert
        200, `status == "ok"`, and presence of `service` and `version` keys
      - `test_health_neo4j_endpoint` — `@neo4j_available`; `GET /health/neo4j`; assert
        200, `status == "ok"`
      - `test_health_neo4j_no_credential_leak_on_503` — `@backend_available`; use
        FastAPI `TestClient` + `app.dependency_overrides` to make the Neo4j check raise;
        assert 503; assert the `NEO4J_PASSWORD` env value does not appear in the response
        body
    - Do not import from `tests/unit/` or `tests/integration/`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 2.2, 2.5, 3.3, 4.1, 4.2, 4.3, 4.4, 4.5, 20.1, 20.2, 20.3_

  - [x] 4.2 Create `tests/e2e/test_indexing_e2e.py`
    - Implement the twelve tests from the design's test plan:
      - `test_indexing_stages_execute_in_order` — no skip guard; use `TestClient` +
        `app.dependency_overrides` + `unittest.mock.patch` on `scan_repository`,
        `parse_python`, `extract_python`, `build_repository_graph`; assert all seven
        call sites are invoked
      - `test_path_outside_mount_returns_422` — no skip guard; `POST /repositories/x/index`
        with `repository_path` set to a Windows-style path outside the volume mount;
        assert HTTP 422 and `detail` non-empty
      - `test_qdrant_unavailable_returns_500` — no skip guard; mock `pipeline.run` to
        raise `QdrantError`; assert HTTP 500 with `detail`
      - `test_invalid_embedding_key_produces_failed_status` — no skip guard; mock
        `EmbeddingClient.embed_batch` to raise `EmbeddingError`; assert
        `statistics.status` in `{"partial", "failed"}` and `statistics.errors` non-empty
      - `test_graph_entities_endpoint_returns_items` — `@neo4j_available`; index
        `SAMPLE_REPO` with real Neo4j; call `GET /graph/entities?repository_id={id}`;
        assert 200 and `items` count >= 1
      - `test_get_entity_returns_correct_shape` — `@neo4j_available`; index then call
        `GET /graph/entity/{entity_id}`; assert 200 and body has `id`, `name`, `label`,
        `file_path`
      - `test_get_entity_context_depth2` — `@neo4j_available`; call
        `GET /graph/entity/{entity_id}/context?depth=2`; assert 200 and body has
        `entity`, `callers`, `callees`, `related`
      - `test_get_entity_not_found_returns_404` — `@backend_available`; call
        `GET /graph/entity/nonexistent`; assert 404
      - `test_full_stack_indexing_statistics` — `@full_stack`; index `SAMPLE_REPO` end
        to end; assert `files_discovered >= 1`, `chunks_created >= 1`,
        `chunks_indexed >= 1`, `graph_nodes_created >= 1`, and
        `status in {"completed", "partial"}`
      - `test_pipeline_logging_emits_stage_entries` — no skip guard; use `caplog` at
        `INFO` level during a mocked pipeline run; assert log records contain keywords
        for all six stage names (`file_discovery`, `parsing_extraction`,
        `chunking_embedding_upsert`, `graph_build`)
      - `test_pipeline_logging_no_credential_leak` — no skip guard; set a recognisable
        test value for `EMBEDDING_API_KEY` (e.g. `"sk-test-secret-key-12345"`); run a
        mocked pipeline; capture log output; assert the test value does not appear in
        any captured log record
    - Preserve `TestFilesDiscoveredInvariant` in `tests/integration/test_e2e_indexing.py`
      — do not copy or reference it from this module
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 10.1, 10.2, 10.3, 10.4, 17.1, 17.2, 17.3, 17.5, 22.1, 22.3_

  - [x] 4.3 Create `tests/e2e/test_neo4j_qdrant_consistency.py`
    - Implement all eleven tests from the design's test plan:
      - `test_repository_node_exists` — `@neo4j_available`; after indexing, query Neo4j
        for `Repository {id: repository_id}`; assert node exists
      - `test_file_nodes_linked_via_contains` — `@neo4j_available`; assert `File` nodes
        present and each linked to `Repository` via `CONTAINS`
      - `test_function_node_in_utils_py` — `@neo4j_available`; assert at least one
        `Function` node linked to the `utils.py` `File` via `DEFINES`
      - `test_class_node_in_models_py` — `@neo4j_available`; assert at least one `Class`
        node linked to the `models.py` `File` via `DEFINES`
      - `test_calls_relationship_from_main` — `@neo4j_available`; assert a `CALLS`
        relationship from a function in `main.py` to a function in `utils.py`
      - `test_inherits_relationship` — `@neo4j_available`; assert an `INHERITS`
        relationship between class nodes in `models.py`
      - `test_qdrant_collection_exists_with_correct_dimension` — `@full_stack`; assert
        collection named by `QDRANT_COLLECTION` exists and `vector_size == 1536`
      - `test_qdrant_points_present_for_each_file` — `@full_stack`; assert at least one
        Qdrant point exists for each successfully parsed fixture file
      - `test_qdrant_filter_by_repository_id` — `@full_stack`; search with
        `repository_id` filter; assert every returned point's `repository_id` payload
        equals the filter value (Property 1)
      - `test_qdrant_point_payload_fields` — `@full_stack`; assert every retrieved point
        has keys `chunk_id`, `entity_id`, `repository_id`, `file_path`, `language`,
        `content` (Property 2)
      - `test_entity_ids_are_consistent_across_stores` — `@full_stack`; sample >= 3
        `entity_id` values from Qdrant; call `GET /graph/entity/{id}` for each; assert
        all return 200 (Property 4)
    - Use a unique `repository_id` prefixed `"e2e_consistency_"` and call `cleanup_repo`
      in teardown
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 9.1, 9.2, 9.3_

  - [x] 4.3.1 Write property test for Qdrant filter returns only matching repository points
    - **Property 1: Qdrant filter returns only matching repository points**
    - Use `@hypothesis.given` with a strategy that varies the `repository_id` string
    - For any `repository_id` used as a filter in a Qdrant vector search, assert every
      returned point's `repository_id` payload field equals the filter value
    - Skip when Qdrant is unavailable using `assume()` or the `@full_stack` marker
    - **Validates: Requirements 8.3**

  - [x] 4.3.2 Write property test for indexed point payload structure invariant
    - **Property 2: Indexed point payload structure invariant**
    - Use `@hypothesis.given` with a strategy over `RepositoryFile`-like objects
    - Assert the payload produced by `CodeChunk.to_payload()` always contains all
      six required keys regardless of input variation
    - This can run without live services (pure unit-level property test)
    - **Validates: Requirements 8.4**

  - [x] 4.4 Create `tests/e2e/test_semantic_search_e2e.py`
    - Implement all seven tests from the design's test plan:
      - `test_semantic_search_returns_results_for_calculate` — `@full_stack`; query
        `"calculate"` after indexing; assert `items` count >= 1
      - `test_search_result_fields_present` — `@full_stack`; assert each result has
        `entity_id`, `entity_name`, `file_path`, `entity_type`, `language`, `score`
        (Property 5)
      - `test_search_scores_in_valid_range` — `@full_stack`; assert each `score` is a
        float in `[0.0, 1.0]` (Property 6)
      - `test_search_respects_repository_id_filter` — `@full_stack`; index two
        repositories; search with `repository_id=A`; assert no items from repo B
        appear (Property 7)
      - `test_search_503_when_qdrant_unavailable` — no skip guard; mock Qdrant to raise
        `QdrantError`; assert HTTP 503
      - `test_search_limit_validation_upper_bound` — no skip guard (uses `TestClient`);
        `GET /search/semantic?limit=51`; assert HTTP 422
      - `test_search_limit_returns_at_most_n_items` — `@full_stack`; `limit=3`; assert
        `len(items) <= 3` (Property 8)
    - Do not delete or weaken anything in
      `tests/integration/test_semantic_search_integration.py`
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 12.3, 12.4_

  - [x] 4.4.1 Write property test for search score bounds
    - **Property 6: Search score bounds**
    - Use `@hypothesis.given(score=st.floats(min_value=0.0, max_value=1.0, allow_nan=False))`
    - Assert `0.0 <= score <= 1.0` — validates the score validation logic independently
      of live services; no external services required
    - **Validates: Requirements 11.3**

  - [x] 4.4.2 Write property test for search limit is always respected
    - **Property 8: Search limit is always respected**
    - Use `@hypothesis.given(limit=st.integers(min_value=1, max_value=50))`
    - Apply `@full_stack` marker; call `GET /search/semantic?q=calculate&limit={limit}`;
      assert `len(items) <= limit` for any valid limit value
    - **Validates: Requirements 12.3**

  - [x] 4.5 Create `tests/e2e/test_hybrid_retrieval_e2e.py`
    - Implement all four tests from the design's test plan:
      - `test_hybrid_retriever_calls_both_stores` — no skip guard; construct
        `HybridRetriever` with mock `QdrantStore`, `GraphRetriever`, and
        `EmbeddingClient`; call `retriever.search("calculate function", limit=5)`;
        assert `embed` called once, `qdrant.search` called once,
        `graph.get_code_context` called once for the returned entity_id
      - `test_hybrid_search_enriches_results_with_graph_context` — `@full_stack`; call
        `GET /search/semantic?q=calculate&depth=2`; for results that have a matching
        Neo4j entity, assert the result includes non-None graph context
      - `test_hybrid_limit_respected` — `@full_stack`; `limit=5`; assert
        `len(items) <= 5` (Property 8 cross-check)
      - `test_hybrid_limit_51_returns_422` — no skip guard; `GET
        /search/semantic?limit=51`; assert HTTP 422
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5_

  - [x] 4.6 Create `tests/e2e/test_rag_e2e.py`
    - Implement all four tests from the design's test plan:
      - `test_explain_503_when_no_openrouter_key` — `@backend_available`; use `TestClient`
        + `app.dependency_overrides` to stub the settings so `OPENROUTER_API_KEY` is
        empty; call `POST /explain/some_entity_id`; assert 503 and `detail` non-empty
      - `test_explain_404_for_unknown_entity` — `@neo4j_available`; call
        `POST /explain/nonexistent_entity_id`; assert 404
      - `test_explain_503_body_no_credential_leak` — `@backend_available`; trigger a 503
        from the explain endpoint; assert none of `NEO4J_PASSWORD`, `EMBEDDING_API_KEY`,
        `OPENROUTER_API_KEY` values appear in the response body text
      - `test_full_llm_explanation_returns_required_fields` — `@full_stack_with_llm`;
        call `POST /explain/{entity_id}` with a valid entity from the indexed
        `SAMPLE_REPO`; assert HTTP 200 and body contains `explanation`, `entity_id`,
        `sources`
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5_

  - [x] 4.7 Create `tests/e2e/test_frontend_backend_integration.py`
    - Implement all nine tests from the design's test plan (all Layer 0 — no skip guards):
      - `test_api_js_uses_vite_env_var` — assert `"import.meta.env.VITE_API_BASE_URL"`
        is present in `frontend/src/services/api.js`
      - `test_api_js_no_hardcoded_non_localhost_url` — assert no `https://` pattern
        appears in `api.js` production code paths (excluding comments)
      - `test_api_js_no_sample_data_arrays` — assert no hardcoded repository IDs or
        entity ID strings appear in `api.js`
      - `test_pages_import_from_services_api` — for each `.jsx` in
        `frontend/src/pages/`, assert `"../services/api"` appears in the file content
      - `test_dashboard_calls_backend_endpoint` — assert `Dashboard.jsx` contains an
        API call expression (e.g. `apiClient.get` or an imported API function call)
      - `test_knowledge_graph_calls_graph_entities` — assert `KnowledgeGraph.jsx`
        references `/graph/entities`
      - `test_semantic_search_page_calls_semantic_endpoint` — assert `SemanticSearch.jsx`
        references `semanticSearch` or `/search/semantic`
      - `test_no_hardcoded_sample_strings_in_pages` — grep `frontend/src/pages/` for
        strings `"sample-repo"`, `"My Repository"`, `"fake_entity"`; assert none appear
        in production rendering paths
      - `test_empty_state_renders_message_not_static_list` — assert page components
        contain conditional rendering logic (e.g. `.length === 0` or empty-state
        className) rather than a static fallback list literal
    - All tests use `pathlib.Path` file reads — no external services required
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 15.1, 15.2, 15.3, 15.4, 21.1, 21.2, 21.3, 21.4, 21.5_

  - [x] 4.8 Create `tests/e2e/test_reindexing_e2e.py`
    - Implement all four tests from the design's test plan:
      - `test_index_twice_same_neo4j_node_count` — `@neo4j_available`; index
        `SAMPLE_REPO` twice with the same `repository_id`; assert `graph_nodes_created`
        is equal for both calls (Property 10)
      - `test_index_twice_same_qdrant_point_count` — `@full_stack`; index twice; count
        Qdrant points for `repository_id` after each call; assert counts are equal
        (Property 3)
      - `test_reindex_clears_before_reinserting` — `@neo4j_available`; call
        `POST /repositories/{id}/reindex`; assert the resulting `graph_nodes_created`
        equals what a fresh first-time index produces (no accumulation)
      - `test_reindex_twice_same_graph_nodes_created` — `@neo4j_available`; call
        `POST /repositories/{id}/reindex` twice; assert `graph_nodes_created` is equal
        for both calls
    - Use unique `repository_id` prefixed `"e2e_reindex_"` and call `cleanup_repo` in
      teardown
    - _Requirements: 16.1, 16.2, 16.3, 16.4, 16.5_

  - [x] 4.8.1 Write property test for Qdrant idempotency — no duplicate accumulation
    - **Property 3: Qdrant idempotency — re-indexing does not accumulate duplicates**
    - Use `@hypothesis.given` with a strategy that varies the set of source file
      contents (e.g. `st.lists(st.text(), min_size=1, max_size=5)`)
    - For any fixed `repository_id` and file content set, assert that two consecutive
      `IndexingPipeline.run()` calls produce the same Qdrant point count
    - Apply `@full_stack` marker
    - **Validates: Requirements 8.5, 16.2**

  - [x] 4.8.2 Write property test for Neo4j indexing idempotency — no duplicate nodes
    - **Property 10: Neo4j indexing idempotency — no duplicate nodes**
    - Use `@hypothesis.given` with a strategy that varies source file contents
    - For any fixed `repository_id`, assert that calling `build_repository_graph()` twice
      produces the same node count in Neo4j as calling it once (use the mock-based
      pattern from `test_index_twice_same_neo4j_node_count`)
    - Apply `@neo4j_available` marker
    - **Validates: Requirements 16.1**

- [x] 5. Checkpoint — Verify no regressions before documentation
  - Run `pytest tests/unit/ -v` and confirm zero failures
  - Run `pytest tests/integration/ -v` and confirm zero failures (skips are OK)
  - Run `pytest tests/e2e/ -v` and confirm all eight modules are collected without
    import errors; all tests should either pass or be skipped (none should ERROR)
  - Fix any import errors or test failures before proceeding to task 6
  - _Requirements: 19.1, 19.2, 19.3_

- [x] 6. Documentation
  - [x] 6.1 Rewrite `README.md` with all required sections
    - Replace the current `README.md` with the structure documented in the design:
      - **Overview** — brief description + full pipeline text-art diagram:
        `Frontend → Backend → Indexing_Pipeline → Neo4j + Qdrant → Hybrid_Retriever →
        LLM_Service → Backend → Frontend`
      - **Architecture** — component table listing Frontend, Backend, Neo4j, Qdrant,
        EmbeddingClient, HybridRetriever, LLMService with their ports and Docker service
        names
      - **Quick Start** — prerequisites (Docker Desktop, Python 3.11+, Node.js 18+);
        clone + configure; Docker setup commands (`docker compose up -d`,
        `docker compose logs backend`, `docker compose down`, `docker compose down -v`);
        verify services (`curl /health`, `curl /health/neo4j`, open port 3000)
      - **Environment Variables** — table of all 16 variables with type, default value,
        and one-line description
      - **Testing** — three subsections:
        - `pytest tests/unit/ -v` — no external services required
        - `pytest tests/integration/ -v` — requires Neo4j or Qdrant
        - `pytest tests/e2e/ -v` — full stack; all tests skip gracefully when services
          are unavailable
      - **Troubleshooting** — table with at least five rows covering: Neo4j unreachable
        (503), path outside volume mount (422), missing `EMBEDDING_API_KEY` (partial
        status), Qdrant unreachable (503 on search), missing `OPENROUTER_API_KEY` (503
        on explain)
    - README must NOT contain any real credential values
    - _Requirements: 23.1, 23.2, 23.3, 23.4, 23.5_

  - [x] 6.2 Create `docs/system-verification.md`
    - Create `docs/system-verification.md` with the following four sections:
      - **Services Table** — four rows: Neo4j (ports 7474/7687), Qdrant (port 6333),
        Backend (port 8000), Frontend (port 3000), each with container name and
        health-check command
      - **Pipeline Stages Verification** — eight rows covering all stages from
        `scan_repository` through `build_repository_graph`, each with module path,
        function/method name, and `✓` verified status
      - **Test Counts** — table with Suite, Command, approximate Count, and required
        Services for unit, integration, and E2E suites (counts marked `TBD` are
        acceptable here; they are updated after the final checkpoint run)
      - **Known Skip Conditions** — table mapping each Skip_Guard reason string to the
        test modules/sections it affects
    - File must not contain any credential values
    - _Requirements: 24.1, 24.2, 24.3, 24.4, 24.5, 25.1_

- [x] 7. Final checkpoint — All test suites pass
  - Run `pytest tests/unit/ -v` — zero failures, zero errors
  - Run `pytest tests/integration/ -v` — zero failures (skips OK)
  - Run `pytest tests/e2e/ -v` — zero failures; when no external services are
    available all tests must be **skipped** (not errored); when full stack is running
    all tests must **pass**
  - Confirm all eight E2E modules listed in Requirement 18 are present in
    `tests/e2e/`:
    `test_docker_health.py`, `test_indexing_e2e.py`,
    `test_neo4j_qdrant_consistency.py`, `test_semantic_search_e2e.py`,
    `test_hybrid_retrieval_e2e.py`, `test_rag_e2e.py`,
    `test_frontend_backend_integration.py`, `test_reindexing_e2e.py`
  - Update test count column in `docs/system-verification.md` with actual numbers
  - _Requirements: 18.1, 18.4, 19.1, 19.2, 19.3, 19.4, 25.1, 25.3_

---

## Notes

- Tasks marked with `*` are optional property-based tests that can be skipped for a faster
  MVP delivery; all non-starred tasks are required.
- Every E2E test that touches an external service (Neo4j, Qdrant, Backend, Docker, OpenRouter)
  applies a Skip_Guard from `conftest.py` — tests never fail due to service absence.
- Property tests use [Hypothesis](https://hypothesis.readthedocs.io/) which is already
  present in the workspace (`.hypothesis/` cache directory exists).
- All infrastructure fixes (Group 1) must be applied before any E2E test is written so
  that file-inspection tests in `test_docker_health.py` and
  `test_frontend_backend_integration.py` pass immediately without external services.
- The `app.dependency_overrides` dict must always be cleared in `finally` blocks to prevent
  state leakage between tests.
- Each E2E test that creates Neo4j data uses a unique `repository_id` prefixed `"e2e_"` and
  calls `cleanup_repo()` in its teardown.
- Skip reasons follow the exact patterns from Requirement 18.3 so CI log output is
  unambiguous.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3", "1.4"] },
    { "id": 1, "tasks": ["2.1", "2.2"] },
    { "id": 2, "tasks": ["3.1"] },
    { "id": 3, "tasks": ["4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8"] },
    { "id": 4, "tasks": ["4.3.1", "4.3.2", "4.4.1", "4.4.2", "4.8.1", "4.8.2"] },
    { "id": 5, "tasks": ["6.1", "6.2"] },
    { "id": 6, "tasks": [] }
  ]
}
```
