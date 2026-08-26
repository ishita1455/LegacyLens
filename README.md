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
