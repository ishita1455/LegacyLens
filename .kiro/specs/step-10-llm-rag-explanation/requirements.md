# Requirements Document

## Introduction

Step 10 adds the first complete source-grounded AI explanation pipeline to LegacyLens.

Steps 1-9 built the full static-analysis pipeline: language detection, AST parsing, symbol
resolution, Neo4j knowledge graph, graph retrieval, FastAPI backend, code chunking, embeddings,
Qdrant vector store, and the repository indexing pipeline. Step 10 adds the final synthesis
layer: given a code entity ID and optional natural-language question, the system retrieves
structural context from Neo4j and semantically relevant code chunks from Qdrant, assembles
grounded evidence, calls an LLM via OpenRouter, and returns a structured explanation.

The core design principle is source grounding: every claim must be traceable to retrieved
evidence. The LLM is explicitly instructed not to invent behaviour, business logic, or
dependencies.

## Requirements

### Functional Requirements

#### REQ-1 Natural-language explanation queries

The POST /explain/{entity_id} endpoint MUST accept an optional query field containing a
free-form natural-language question about the entity.

#### REQ-2 Entity-anchored explanation

The endpoint MUST accept an entity_id path parameter and anchor the explanation to that
entity's graph context from Neo4j.

#### REQ-3 Graph context retrieval

The system MUST retrieve a CodeContext bundle from Neo4j via GraphRetriever.get_code_context(),
covering the entity, its parent file and class, callers, callees, and class hierarchy.

#### REQ-4 Semantic vector retrieval

The system MUST perform a Qdrant semantic search using the existing HybridRetriever.

#### REQ-5 Context assembly

Retrieved graph context and semantic code chunks MUST be combined into a single structured
evidence bundle before the prompt is constructed.

#### REQ-6 Source-grounded prompting

The LLM prompt MUST present all retrieved evidence and explicitly instruct the model to
answer only from the supplied evidence, acknowledge uncertainty, and not speculate.

#### REQ-7 OpenRouter LLM integration

The system MUST call an LLM via OpenRouter using an OpenAI-compatible client. Configuration
MUST come from environment variables: OPENROUTER_API_KEY, OPENROUTER_BASE_URL,
OPENROUTER_MODEL, OPENROUTER_MAX_TOKENS, OPENROUTER_TEMPERATURE. No API key is ever
hard-coded.

#### REQ-8 Structured API response

The endpoint MUST return: entity_id, entity_name, entity_type, explanation, query,
sources (list of evidence), model name, and grounded boolean.

#### REQ-9 Graceful degradation when services unavailable

When Neo4j, Qdrant, or OpenRouter is unavailable the endpoint MUST return 503 with a
user-readable message. No stack trace or API key MUST be exposed.

#### REQ-10 No hallucination when evidence is absent

When no evidence is retrieved the prompt MUST direct the LLM to state the information is
not available rather than inventing an answer.

#### REQ-11 Input validation

depth MUST be between 1-5, limit between 1-20.

#### REQ-12 Test coverage

Unit tests MUST cover LLM client, prompt builder, RAG service, and API endpoint without
any external services. Integration tests MUST auto-skip when services absent.

### Non-Functional Requirements

- Security: API keys from environment only, never in logs or responses.
- Compatibility: All 514 existing unit tests MUST continue to pass.
- Testability: Every new class independently testable via constructor injection.

## Acceptance Criteria

| ID | Criterion | Pass Condition |
|---|---|---|
| AC-1 | Entity explanation | POST /explain/{entity_id} returns 200 with non-empty explanation |
| AC-2 | Entity not found | Returns 404 |
| AC-3 | LLM not configured | Returns 503 |
| AC-4 | Invalid depth | Returns 422 |
| AC-5 | Evidence included | sources list non-empty when evidence found |
| AC-6 | Regression | All 514 pre-existing tests pass |
| AC-7 | No secrets | API key never in any response or log |
| AC-8 | New tests pass | Step 10 unit tests pass without external services |
| AC-9 | Integration skip | Integration tests skip when services absent |
| AC-10 | Docs updated | /docs and /openapi.json include /explain |
