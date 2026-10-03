# System Verification

This document describes the services, pipeline stages, test suites, and skip conditions for
the LegacyLens system. Use it as a reference when verifying a deployment or diagnosing CI
failures.

---

## Services Table

| Service  | Ports                        | Container Name      | Health-check Command                        |
|----------|------------------------------|---------------------|---------------------------------------------|
| Neo4j    | 7474 (HTTP), 7687 (Bolt)     | legacylens-neo4j    | `curl -s http://localhost:7474`             |
| Qdrant   | 6333 (REST)                  | legacylens-qdrant   | `curl -s http://localhost:6333/healthz`     |
| Backend  | 8000                         | legacylens-backend  | `curl -s http://localhost:8000/health`      |
| Frontend | 3000                         | legacylens-frontend | Open http://localhost:3000 in browser       |

---

## Pipeline Stages Verification

| Stage                    | Module Path                                  | Function / Method                  | Status |
|--------------------------|----------------------------------------------|------------------------------------|--------|
| file_discovery           | analyzer/ingestion/scanner.py                | scan_repository()                  | ✓      |
| parsing_extraction (Python) | analyzer/parsers/python/parser.py         | parse_python()                     | ✓      |
| parsing_extraction (Java)   | analyzer/parsers/java/parser.py           | parse_java()                       | ✓      |
| cim_extraction           | analyzer/extraction/python_extractor.py      | extract_python()                   | ✓      |
| chunking                 | analyzer/chunking/chunker.py                 | CodeChunker.chunk_files()          | ✓      |
| embedding                | analyzer/embeddings/client.py                | EmbeddingClient.embed_batch()      | ✓      |
| qdrant_upsert            | analyzer/vectorstore/qdrant_store.py         | QdrantStore.upsert_batch()         | ✓      |
| graph_build              | analyzer/graph/builder.py                    | build_repository_graph()           | ✓      |

---

## Test Counts

| Suite       | Command                        | Count           | Required Services                                          |
|-------------|--------------------------------|-----------------|------------------------------------------------------------|
| Unit        | `pytest tests/unit/ -v`        | 642 (all pass)  | None                                                       |
| Integration | `pytest tests/integration/ -v` | 79 (9 pass, 70 skip) | Neo4j or Qdrant (tests auto-skip if absent)          |
| E2E         | `pytest tests/e2e/ -v`         | 66 (25 pass, 41 skip) | Full stack (tests skip gracefully when unavailable) |

---

## Known Skip Conditions

| Skip_Guard Reason                                   | Affected Test Modules / Sections                                                                                       |
|-----------------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| Backend not reachable                               | test_docker_health.py, test_rag_e2e.py, test_semantic_search_e2e.py                                                   |
| Neo4j not reachable                                 | test_neo4j_qdrant_consistency.py, test_indexing_e2e.py, test_reindexing_e2e.py, test_rag_e2e.py                        |
| Qdrant not reachable                                | test_neo4j_qdrant_consistency.py, test_semantic_search_e2e.py, test_reindexing_e2e.py                                  |
| EMBEDDING_API_KEY not set                           | test_neo4j_qdrant_consistency.py (full_stack sections), test_semantic_search_e2e.py, test_hybrid_retrieval_e2e.py, test_reindexing_e2e.py |
| Docker daemon not available                         | test_docker_health.py (docker-dependent tests)                                                                         |
| Neo4j, Qdrant, or EMBEDDING_API_KEY not available   | All tests decorated with @full_stack marker                                                                            |
| OPENROUTER_API_KEY not set or services unavailable  | test_rag_e2e.py (test_full_llm_explanation_returns_required_fields), tests decorated with @full_stack_with_llm         |
