# Bugfix Requirements Document

## Introduction

When a repository is indexed through the POST `/repositories/{repository_id}/index` endpoint, the system successfully:
- Scans and parses source files
- Creates code chunks
- Generates embeddings
- Stores vectors in Qdrant

However, Neo4j contains **zero entities** (Files, Classes, Functions, Methods) after indexing completes. This prevents the following features from working:
- Code Explorer entity display (shows "No classes found", "No functions found")
- Knowledge Graph visualization (empty graph)
- Complexity Heat Map (no data)
- Impact Analysis (no data)
- Semantic Search entity context (limited results)

**Impact**: The knowledge graph is non-functional after initial indexing, breaking multiple UI features.

**Observed Behavior**: Running the `/reindex` endpoint successfully creates entities in Neo4j, which suggests the graph building logic exists but is not being executed correctly during initial indexing.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN a repository is indexed via POST `/repositories/{repository_id}/index` with valid source files containing classes and functions THEN the system creates 0 entities in Neo4j (count=0 for File, Class, Function, Method nodes)

1.2 WHEN the indexing completes successfully with status="completed" and chunks_created > 0 THEN the response returns graph_nodes_created=0 and graph_relationships_created=0

1.3 WHEN querying GET `/graph/entities?repository_id={id}` after initial indexing THEN the API returns {"items": [], "count": 0}

### Expected Behavior (Correct)

2.1 WHEN a repository is indexed via POST `/repositories/{repository_id}/index` with valid source files containing classes and functions THEN the system SHALL create File, Class, Function, and Method nodes in Neo4j corresponding to the extracted code entities

2.2 WHEN the indexing completes successfully with parsed Python or Java files THEN the response SHALL return graph_nodes_created > 0 and graph_relationships_created >= 0 reflecting the actual entities created

2.3 WHEN querying GET `/graph/entities?repository_id={id}` after initial indexing THEN the API SHALL return a list of entities extracted from the repository source files

2.4 WHEN the graph building step encounters an error during indexing THEN the system SHALL log the error, include it in the response errors array, and set status to "partial" instead of "completed"

### Unchanged Behavior (Regression Prevention)

3.1 WHEN a repository is indexed THEN the system SHALL CONTINUE TO successfully create chunks in Qdrant with chunks_indexed > 0

3.2 WHEN a repository is indexed THEN the system SHALL CONTINUE TO return statistics showing files_discovered, files_processed, chunks_created, and embedding_batches

3.3 WHEN source file parsing fails for unsupported or invalid files THEN the system SHALL CONTINUE TO log warnings and increment files_failed counter without blocking the entire indexing process

3.4 WHEN the POST `/repositories/{repository_id}/reindex` endpoint is called THEN the system SHALL CONTINUE TO successfully create entities in Neo4j (this is the workaround that currently works)

3.5 WHEN repositories are listed or queried THEN the system SHALL CONTINUE TO return repository nodes from Neo4j correctly
