# LegacyLens

## Description
LegacyLens is an AI-powered platform for understanding legacy software repositories. It combines static analysis, knowledge graphs, and semantic retrieval to help developers navigate, explain, and reason about complex codebases.

## Objective
To provide developers and teams with deep, context-aware insights into legacy codebases — enabling code explanation, business-rule extraction, and change-impact analysis through a hybrid graph + vector retrieval pipeline backed by LLM generation.

## Initial Supported Languages
- Python
- Java

## Planned Technology Stack

| Layer | Technology |
|---|---|
| AST Parsing | Tree-sitter |
| Knowledge Graph | Neo4j |
| Vector Store | Qdrant |
| LLM Access | OpenRouter |
| Backend API | FastAPI |
| Frontend | React |
| Embeddings | Configurable via OpenRouter |

---

## Quick Start

### 1. Clone and install dependencies

```bash
git clone <repo-url>
cd LegacyLens
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy `.env.example` to `.env` and fill in the required values:

```bash
cp .env.example .env
```

Required variables:

| Variable | Description | Example |
|---|---|---|
| `NEO4J_URI` | Bolt URI of your Neo4j instance | `bolt://localhost:7687` |
| `NEO4J_USERNAME` | Neo4j database user | `neo4j` |
| `NEO4J_PASSWORD` | Neo4j database password | `your_password_here` |
| `NEO4J_DATABASE` | Logical database name | `neo4j` *(default)* |
| `OPENROUTER_API_KEY` | OpenRouter API key | *(future use)* |
| `QDRANT_URL` | Qdrant vector store URL | *(future use)* |

### 3. Start Neo4j

```bash
docker compose up -d neo4j
```

Neo4j will be available at:
- Browser UI: http://localhost:7474
- Bolt (driver): bolt://localhost:7687

### 4. Build the knowledge graph

```python
from analyzer.ingestion.scanner import scan_repository
from analyzer.extraction.python_extractor import extract_python
from analyzer.extraction.java_extractor import extract_java
from analyzer.parsers.python.parser import parse_python
from analyzer.parsers.java.parser import parse_java
from analyzer.graph import Neo4jClient, GraphSchema, build_repository_graph

# 1. Scan repository
manifest = scan_repository("/path/to/your/repo")

# 2. Extract CIM from each file
repo_files = []
for fm in manifest.supported_files:
    src = open(fm.absolute_path, "rb").read()
    if fm.language == "python":
        pr = parse_python(src)
        rf = extract_python(pr, file_path=fm.absolute_path, file_id=fm.sha256)
    elif fm.language == "java":
        pr = parse_java(src)
        rf = extract_java(pr, file_path=fm.absolute_path, file_id=fm.sha256)
    else:
        continue
    repo_files.append(rf)

# 3. Connect to Neo4j, apply schema, build graph
client = Neo4jClient.from_env()
client.connect()

GraphSchema(client).apply()

stats = build_repository_graph(
    repository_files=repo_files,
    repository_name=manifest.repository_name,
    client=client,
    repository_id=manifest.repository_id,
)

print(f"Files:    {stats.files_processed}")
print(f"Classes:  {stats.classes}")
print(f"Methods:  {stats.methods}")
print(f"Funcs:    {stats.functions}")
print(f"Calls ✓:  {stats.calls_resolved}")
print(f"Calls ✗:  {stats.calls_unresolved}")
print(f"Inherits: {stats.inheritance_relationships}")

client.close()
```

---

## Graph Schema

### Nodes

| Label | Key properties |
|---|---|
| `Repository` | `id`, `name` |
| `File` | `id`, `file_path`, `language` |
| `Class` | `id`, `name`, `file_path`, `start_line`, `end_line` |
| `Function` | `id`, `name`, `file_path`, `start_line`, `end_line`, `return_type` |
| `Method` | `id`, `name`, `file_path`, `parent_class`, `start_line`, `end_line`, `return_type` |

All `id` values are stable 16-character SHA-256 digests derived from
`<file_path>::<qualified_name>`, matching the extractor IDs exactly.

### Relationships

| Relationship | From → To | Meaning |
|---|---|---|
| `CONTAINS` | `Repository` → `File` | File belongs to this repository |
| `CONTAINS` | `Class` → `Method` | Method is defined inside this class |
| `DEFINES` | `File` → `Class` | File defines this class |
| `DEFINES` | `File` → `Function` | File defines this module-level function |
| `DEFINES` | `File` → `Method` | File defines this method |
| `CALLS` | `Function`/`Method` → `Function`/`Method` | Resolved call dependency |
| `INHERITS` | `Class` → `Class` | Extends / implements relationship |

> **Note:** Only calls with `resolution_status == "resolved"` produce a
> `CALLS` edge. Unresolved and ambiguous calls are silently skipped.

### Visual overview

```
(:Repository)-[:CONTAINS]->(:File)
(:File)-[:DEFINES]->(:Class)
(:File)-[:DEFINES]->(:Function)
(:File)-[:DEFINES]->(:Method)
(:Class)-[:CONTAINS]->(:Method)
(:Function)-[:CALLS]->(:Function|:Method)
(:Method)-[:CALLS]->(:Function|:Method)
(:Class)-[:INHERITS]->(:Class)
```

---

## Example Cypher Queries

Open the Neo4j Browser at http://localhost:7474 and try these queries.

### List all classes

```cypher
MATCH (c:Class)
RETURN c.name AS class, c.file_path AS file
ORDER BY c.name
```

### Show all methods belonging to a class

```cypher
MATCH (c:Class {name: 'Dog'})-[:CONTAINS]->(m:Method)
RETURN m.name AS method, m.start_line AS line
ORDER BY m.start_line
```

### Find all callers of a method or function

```cypher
MATCH (caller)-[:CALLS]->(callee {name: 'calculate'})
RETURN caller.name AS caller, labels(caller)[0] AS type, caller.file_path AS file
ORDER BY caller.name
```

### Find all callees of a function or method

```cypher
MATCH (caller {name: 'process'})-[:CALLS]->(callee)
RETURN callee.name AS callee, labels(callee)[0] AS type, callee.file_path AS file
ORDER BY callee.name
```

### Show all inheritance relationships

```cypher
MATCH (child:Class)-[:INHERITS]->(parent:Class)
RETURN child.name AS child, parent.name AS parent
ORDER BY child.name
```

---

## Running Tests

```bash
# All unit tests (no Neo4j required)
python -m pytest tests/unit/ -v

# Integration tests (requires running Neo4j)
python -m pytest tests/integration/ -v

# Full suite
python -m pytest tests/ -v
```

Integration tests skip automatically when Neo4j is not reachable.

---

## Development Phases

1. **Phase 1 – Project Setup**: Directory structure, configuration, tooling
2. **Phase 2 – Repository Ingestion**: Local repo loading, file discovery, language identification ✅
3. **Phase 3 – AST Parsing & Static Analysis**: Tree-sitter parsing for Python and Java, structural extraction ✅
4. **Phase 4 – Symbol & Call Resolution**: Cross-file symbol index and deterministic call resolver ✅
5. **Phase 5 – Knowledge Graph Construction**: Neo4j graph of files, classes, functions, and call/inheritance relationships ✅
6. **Phase 6 – Code Chunking & Embeddings**: Semantic chunking, embedding generation, Qdrant indexing
7. **Phase 7 – Hybrid Retrieval**: Graph + vector retrieval pipeline
8. **Phase 8 – LLM Generation**: OpenRouter-backed code explanation, business-rule extraction, change-impact analysis
9. **Phase 9 – Frontend**: React-based code viewer, dependency graph visualisation, and chat interface
10. **Phase 10 – Evaluation**: Benchmarking against direct LLM, vector RAG, graph RAG, and hybrid retrieval baselines

---

## Step 6 — Graph Retrieval

### Why retrieval is needed

Step 5 wrote the code-intelligence graph into Neo4j. Step 6 provides a
clean, read-only Python API so that all later pipeline stages — RAG
context assembly, LLM prompting, API endpoints — can query the graph
without writing raw Cypher themselves.

The retrieval layer is intentionally thin: translate a Python call into a
parameterised Cypher query, map the result rows into typed Python objects,
return them. No caching, no business logic.

### How GraphRetriever works

```python
from analyzer.graph import Neo4jClient
from analyzer.retrieval import GraphRetriever

client = Neo4jClient.from_env()
client.connect()
retriever = GraphRetriever(client)
```

Every method calls `client.execute_read()` (read-only transaction). Write
transactions (`execute_query`) are never issued by the retriever.

All queries are parameterised — no user-supplied values are ever
interpolated into the Cypher string.

### Supported queries

| Method | Description |
|---|---|
| `get_repository(id)` | Single Repository node |
| `get_file(id)` | Single File node |
| `get_class(id)` | Single Class node |
| `get_function(id)` | Single Function node |
| `get_method(id)` | Single Method node |
| `get_file_definitions(file_id)` | All Class / Function / Method nodes defined in a file |
| `get_files_in_repository(repo_id)` | All File nodes in a repository |
| `get_class_methods(class_id)` | All Methods contained by a Class |
| `get_class_parents(class_id)` | Direct parent classes (INHERITS) |
| `get_class_children(class_id)` | Direct child classes (INHERITS) |
| `get_callers(entity_id)` | Entities with a direct CALLS edge into this entity |
| `get_callees(entity_id)` | Entities this entity directly calls |
| `get_dependencies(entity_id)` | Transitive callees (up to 5 hops) |
| `get_dependents(entity_id)` | Transitive callers (up to 5 hops) |
| `get_related_code(entity_id, depth)` | All code reachable within N CALLS hops |
| `get_entity_context(entity_id, depth)` | Dict of callers, callees, class sub-graph |
| `get_code_context(entity_id, max_depth)` | Full `CodeContext` bundle (see below) |
| `find_entity_by_name(name)` | First Class / Function / Method with this name |
| `find_entities_by_name(name)` | All entities with this name |
| `find_entities_in_file(file_id)` | Alias for `get_file_definitions` |
| `search_code_entities(query)` | Case-insensitive substring search over entity names |

### Result types

**`GraphEntity`** — a single node with `id`, `label`, and `properties`.
Convenience properties (`name`, `file_path`, `start_line`, etc.) are
available directly.

**`GraphRelationship`** — a directed edge with `source_id`, `target_id`,
`rel_type`, and optional `properties`.

**`CodeContext`** — a structured bundle ready for LLM prompting:

```python
ctx = retriever.get_code_context(entity_id, max_depth=2)
print(ctx.entity)          # the entity itself
print(ctx.file)            # the File that defines it
print(ctx.parent_class)    # the Class if entity is a Method
print(ctx.methods)         # Methods if entity is a Class
print(ctx.parents)         # parent classes (INHERITS)
print(ctx.children)        # child classes (INHERITS)
print(ctx.callers)         # who calls this entity
print(ctx.callees)         # what this entity calls
print(ctx.related_entities) # reachable within max_depth hops

# Serialise for LLM prompt construction
d = ctx.to_dict()
```

### How graph context will be supplied to the LLM (Step 7)

Step 7 will call `get_code_context(entity_id)` to assemble the graph
neighbourhood of a requested entity, then format `ctx.to_dict()` into a
structured prompt section:

```
[Context]
Entity: Dog.bark (Method, /repo/dog.py:2-5)
Class:  Dog (inherits Animal)
Callers: run (Dog)
Callees: formatSound (Formatter)
Related: Animal.speak, Formatter.formatSound

[Source code retrieved from Qdrant]
...
```

This hybrid graph + vector context will be injected into the LLM prompt
alongside retrieved code chunks, enabling accurate code explanation and
change-impact analysis.

### Example usage

```python
from analyzer.graph import Neo4jClient
from analyzer.retrieval import GraphRetriever

client = Neo4jClient.from_env()
client.connect()
retriever = GraphRetriever(client)

# Look up an entity by name
entity = retriever.find_entity_by_name("calculate")

# Get the full context bundle
ctx = retriever.get_code_context(entity.id, max_depth=2)

# Who calls calculate()?
for caller in ctx.callers:
    print(f"  {caller.label}: {caller.name} in {caller.file_path}")

# What does calculate() call?
for callee in ctx.callees:
    print(f"  → {callee.name}")

# Serialise for downstream use
import json
print(json.dumps(ctx.to_dict(), indent=2))

client.close()
```

---

## Step 7 — FastAPI Backend

### Why the backend layer exists

Steps 1–6 built a complete code-intelligence pipeline entirely in Python:
ingestion → AST parsing → symbol resolution → Neo4j graph → graph retrieval.
Step 7 wraps that pipeline in a production-ready **FastAPI** application so
that any client — a React frontend, a CLI tool, a Jupyter notebook, or a CI
pipeline — can query it over HTTP without importing analyzer internals.

### Architecture

```
Repository (local path)
    ↓  analyzer/ingestion
File discovery & metadata
    ↓  analyzer/extraction  (tree-sitter)
AST / Code Intelligence Model
    ↓  analyzer/resolution
Symbol Index + Call Resolution
    ↓  analyzer/graph  (Neo4j)
Knowledge Graph Storage
    ↓  analyzer/retrieval
Graph Retrieval (GraphRetriever)
    ↓  backend/  (FastAPI)
REST API
    ↓
Future React Frontend  /  CLI  /  other consumers
```

### How to start the API

```bash
# 1. Copy and fill in environment variables
cp .env.example .env
# Edit .env: set NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD

# 2. Start Neo4j
docker compose up -d neo4j

# 3. Start the API (development mode with auto-reload)
uvicorn backend.main:app --reload
```

The server starts on **http://localhost:8000**.

### Swagger / ReDoc

| URL | Description |
|---|---|
| http://localhost:8000/docs | Swagger UI — interactive API explorer |
| http://localhost:8000/redoc | ReDoc — clean reference documentation |
| http://localhost:8000/openapi.json | Raw OpenAPI schema |

### API endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Liveness check — always 200 if the process is running |
| GET | `/health/neo4j` | Neo4j connectivity check (200 ok / 503 unavailable) |
| GET | `/repositories/{id}` | Fetch a repository node |
| GET | `/repositories/{id}/files` | List all files in a repository |
| GET | `/repositories/{id}/graph` | Repository graph summary |
| GET | `/graph/entity/{id}` | Resolve any entity by its stable ID |
| GET | `/graph/entity/{id}/context?depth=2` | Full CodeContext bundle |
| GET | `/graph/entity/{id}/callers` | Direct callers (CALLS edges in) |
| GET | `/graph/entity/{id}/callees` | Direct callees (CALLS edges out) |
| GET | `/graph/entity/{id}/dependencies` | Transitive callees (≤ 5 hops) |
| GET | `/graph/entity/{id}/dependents` | Transitive callers (≤ 5 hops) |
| GET | `/graph/entity/{id}/related?depth=1` | All code reachable within N hops |
| GET | `/search/entities?q=<query>` | Case-insensitive name search |
| GET | `/search/name/{name}` | Exact name lookup |

### Example API calls

```bash
# Health check
curl http://localhost:8000/health

# Neo4j connectivity
curl http://localhost:8000/health/neo4j

# Get a repository
curl http://localhost:8000/repositories/<repo_id>

# Find all entities named "calculate"
curl "http://localhost:8000/search/name/calculate"

# Substring search
curl "http://localhost:8000/search/entities?q=calc"

# Get full context for an entity (depth 2)
curl "http://localhost:8000/graph/entity/<entity_id>/context?depth=2"

# Who calls this function?
curl http://localhost:8000/graph/entity/<entity_id>/callers

# What does this function call?
curl http://localhost:8000/graph/entity/<entity_id>/callees
```

### How the React frontend will consume it

The future React frontend (Step 9) will call these endpoints via `fetch` or
`axios`.  CORS is pre-configured to allow requests from the React dev server
ports (`3000`, `5173`, `8080`).  The `CORS_ORIGINS` environment variable can
be set to add additional origins without changing code.

```javascript
// Example React fetch
const resp = await fetch(`/graph/entity/${entityId}/context?depth=2`);
const ctx  = await resp.json();
// ctx.entity, ctx.callers, ctx.callees, ctx.methods, ctx.parents …
```

### Running the backend tests

```bash
# Unit tests only (no Neo4j needed)
python -m pytest tests/unit/test_backend/ -v

# Integration tests (Neo4j must be running)
python -m pytest tests/integration/test_api.py -v

# Full suite
python -m pytest tests/ -v
```

---

---

## Step 8 — Semantic Search: Chunking, Embeddings, Qdrant & Hybrid Retrieval

### Why Step 8 exists

Steps 1–7 gave LegacyLens a graph-based code-intelligence API. Step 8 adds
**semantic search** — the ability to find relevant code using natural language
(`"function that calculates tax"`) rather than exact names. It does this by
combining two complementary retrieval strategies:

| Strategy | Strengths |
|---|---|
| Graph (Step 6) | Exact structural context — callers, callees, inheritance |
| Vector (Step 8) | Fuzzy semantic similarity — concept matching, synonym handling |

### Architecture / data flow

```
Source files (RepositoryFile CIM objects)
    ↓  analyzer/chunking/chunker.py
CodeChunk records (one per function / method / class)
    ↓  analyzer/embeddings/client.py   →  OpenAI-compatible API
Dense float vectors  [1536-dim]
    ↓  analyzer/vectorstore/qdrant_store.py
Qdrant collection  (cosine similarity, vector index)

Query: "function that calculates tax"
    ↓  EmbeddingClient.embed(query)
Query vector
    ↓  QdrantStore.search(query_vector, limit=10)
Top-k VectorSearchResult hits
    ↓  GraphRetriever.get_code_context(entity_id)  (for each hit)
HybridSearchResult  (score + graph context bundle)
    ↓  GET /search/semantic?q=…
JSON response to the React frontend
```

### Code chunking

`CodeChunker` converts CIM objects into `CodeChunk` records at AST-entity
granularity — each function, method, and class becomes one chunk. Chunk IDs
are deterministic (`sha256("<entity_id>:chunk")[:16]`) so re-indexing is
always idempotent.

```python
from analyzer.chunking import chunk_repository_files

chunks = chunk_repository_files(
    repository_files=repo_files,   # List[RepositoryFile]
    repository_id="my_repo_id",
)
# Each chunk: chunk_id, entity_id, file_path, language, entity_type,
#             entity_name, content, start_line, end_line, metadata
```

### Embeddings

`EmbeddingClient` uses any OpenAI-compatible embedding API:

```python
from analyzer.embeddings import EmbeddingClient, EmbeddingConfig

config = EmbeddingConfig.from_env()   # reads EMBEDDING_API_KEY etc.
client = EmbeddingClient(config)

vector = client.embed("function that calculates tax")       # single
vectors = client.embed_batch(["text 1", "text 2", "text 3"]) # batch
```

### Qdrant vector store

`QdrantStore` manages the collection and provides typed search results:

```python
from analyzer.vectorstore import QdrantStore, QdrantConfig

store = QdrantStore(QdrantConfig.from_env())
store.ensure_collection()           # idempotent

store.upsert(chunk.chunk_id, vector, chunk.to_payload())

results = store.search(query_vector, limit=10, repository_id="my_repo")
for r in results:
    print(r.entity_id, r.entity_name, r.score)
```

### HybridRetriever

`HybridRetriever` orchestrates the full pipeline:

```python
from analyzer.retrieval import HybridRetriever

hybrid = HybridRetriever(
    graph_retriever=retriever,   # GraphRetriever
    qdrant_store=store,          # QdrantStore
    embedding_client=client,     # EmbeddingClient
)

results = hybrid.search("function that validates user input", limit=5)
for r in results:
    print(r.entity_name, r.score)
    if r.context:
        print("  callers:", [c.name for c in r.context.callers])
```

### Start Qdrant

```bash
docker compose up -d qdrant
# Qdrant REST:  http://localhost:6333
# Qdrant gRPC:  localhost:6334
```

### Required environment variables (Step 8)

| Variable | Description | Default |
|---|---|---|
| `QDRANT_URL` | Qdrant REST URL | `http://localhost:6333` |
| `QDRANT_API_KEY` | Qdrant Cloud API key | *(empty = local)* |
| `QDRANT_COLLECTION` | Collection name | `legacylens_code` |
| `EMBEDDING_API_KEY` | **Required.** API key for embedding service | — |
| `EMBEDDING_BASE_URL` | Base URL of OpenAI-compatible API | `https://api.openai.com/v1` |
| `EMBEDDING_MODEL` | Embedding model name | `text-embedding-3-small` |
| `EMBEDDING_DIMENSION` | Vector dimension | `1536` |

### New API endpoint

```
GET /search/semantic?q=<query>&limit=10&depth=1&repository_id=<id>
```

| Parameter | Type | Default | Constraints |
|---|---|---|---|
| `q` | string | required | min 1 char |
| `limit` | int | 10 | 1–50 |
| `depth` | int | 1 | 1–5 (graph context depth) |
| `repository_id` | string | *(all repos)* | optional filter |

Returns `503` when Qdrant or the embedding service is unavailable.

**Example:**

```bash
curl "http://localhost:8000/search/semantic?q=function+that+calculates+tax&limit=5"
```

### Limitations

- **No automatic indexing** — chunks must be upserted manually after
  extraction. A `POST /repositories/{id}/index` pipeline endpoint is planned
  for Step 9.
- **Object-receiver ambiguity** — the extractor strips receiver objects, so
  `obj.method()` and `method()` share the same callee name in the CIM. The
  vector score handles semantic disambiguation partially.
- **Embedding cost** — re-indexing large repositories requires many embedding
  API calls. Batch upsert via `upsert_batch` is provided to minimise calls.
- **No authentication** — the API is open. JWT/OAuth middleware should be
  added before internet-facing deployment.

---

## Step 9 � Indexing Pipeline & Repository-Level API

### Purpose

Step 8 built the chunking, embedding, and Qdrant infrastructure but had no
API surface. Step 9 closes that gap: a single `POST /repositories/{id}/index`
call orchestrates the full scan ? chunk ? embed ? upsert workflow for an
entire repository. The result is immediately queryable via
`GET /search/semantic`.

### Architecture

```
POST /repositories/{id}/index
  body: { "repository_path": "/path/to/repo" }
         ?
  1. GraphRetriever.get_repository(id)     ? verify in Neo4j
         ?
  2. scan_repository(repository_path)      ? RepositoryManifest
         ?
  3. parse + extract CIM (python/java)     ? List[RepositoryFile]
         ?
  4. IndexingPipeline.run(id, repo_files)
       a. QdrantStore.ensure_collection()
       b. QdrantStore.delete_by_repository(id)   ? idempotency
       c. CodeChunker.chunk_files()              ? List[CodeChunk]
       d. EmbeddingClient.embed_batch()          ? vectors (batched)
       e. QdrantStore.upsert_batch()             ? Qdrant
       f. Return IndexingStats
         ?
  5. _STATUS_STORE[id] = (stats, timestamp)
         ?
  6. 200 IndexResponse
```

### New files

| File | Purpose |
|------|---------|
| `analyzer/pipeline/__init__.py` | Package export |
| `analyzer/pipeline/indexing_pipeline.py` | `IndexingPipeline`, `IndexingStats` |
| `backend/schemas/indexing.py` | `IndexStatistics`, `IndexRequest`, `IndexResponse`, `IndexStatusResponse` |

### New API endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/repositories/{id}/index` | Scan, chunk, embed and index a repository |
| `GET` | `/repositories/{id}/index/status` | Return the last indexing result |

### Example requests

```bash
# Trigger indexing
curl -X POST http://localhost:8000/repositories/<repo_id>/index \
  -H "Content-Type: application/json" \
  -d '{"repository_path": "/absolute/path/to/repo"}'

# Check indexing status
curl http://localhost:8000/repositories/<repo_id>/index/status
```

### Example response (POST /index)

```json
{
  "message": "Indexing complete.",
  "statistics": {
    "repository_id": "abc123...",
    "files_processed": 12,
    "chunks_created": 87,
    "chunks_indexed": 87,
    "embedding_batches": 1,
    "status": "completed",
    "errors": []
  }
}
```

### Idempotent indexing

Running `POST /repositories/{id}/index` twice is safe.
`delete_by_repository` is always called before upsert, so no duplicate
vectors accumulate in Qdrant.

### Configuration

No new environment variables are required for Step 9.
All configuration (Qdrant URL, embedding API key, etc.) uses the Step 8
variables already documented in `.env.example`.

### Testing

```bash
# Unit tests only (always green � no external services needed)
python -m pytest tests/unit/test_pipeline/ tests/unit/test_backend/test_indexing_api.py -v

# Integration tests (auto-skip without Qdrant)
python -m pytest tests/integration/test_indexing_pipeline_integration.py -v
```

### Known limitations

- **In-memory status store** � `_STATUS_STORE` is a module-level dict, so
  indexing status is lost on process restart and is not safe for multi-worker
  deployments. A persistent store (database table or cache) would be needed
  for production.
- **Synchronous execution** � indexing runs in the request lifecycle. Large
  repositories may cause long-running HTTP requests. An async task queue
  (ARQ, Celery) would improve this in a production deployment.
- **File reading** � the endpoint reads source files from disk at the given
  `repository_path`. The path must be accessible from the server process.
