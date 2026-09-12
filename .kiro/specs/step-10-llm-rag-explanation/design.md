# Design Document

## Overview

Step 10 builds the LLM Explanation and RAG Pipeline on top of Steps 1-9. It introduces
an OpenRouter LLM client (analyzer/llm/), a prompt builder, and a RAG orchestration
service (analyzer/rag/). A new FastAPI router exposes POST /explain/{entity_id}.

All existing components are reused without modification: GraphRetriever, HybridRetriever,
QdrantStore, and EmbeddingClient are injected as dependencies.

## Architecture

The request flow:

1. User sends POST /explain/{entity_id} with optional query body
2. ExplanationService calls GraphRetriever.get_code_context() to get graph evidence
3. ExplanationService calls HybridRetriever.search() to get semantic code chunks
4. PromptBuilder.build() assembles evidence into a grounded prompt
5. LLMClient.complete() calls OpenRouter
6. ExplanationResponse is returned with explanation + sources

## Components and Interfaces

### analyzer/llm/client.py

LLMConfig dataclass: api_key, base_url, model, max_tokens, temperature.
Methods: from_env() classmethod, is_configured property.

LLMClient class:
- __init__(config: LLMConfig)
- complete(user_prompt, system_prompt) -> str
- Uses openai.OpenAI with configurable base_url (lazy import)
- Raises LLMConfigError when key absent
- Raises LLMError on API failure

LLMConfigError(Exception): missing/invalid configuration
LLMError(Exception): API call failure

### analyzer/llm/prompt_builder.py

PromptBuilder class:
- __init__(max_chunk_chars=500)
- build(question, graph_context, semantic_chunks) -> tuple[str, str]
  Returns (system_prompt, user_prompt)

System prompt: answer only from evidence, acknowledge uncertainty, do not invent.
User prompt sections: [Question], [Graph Evidence], [Semantic Evidence], [Instructions].

### analyzer/rag/explanation_service.py

SourceReference dataclass: source, entity_id, entity_name, entity_type, file_path, score, chunk_id

ExplanationResult dataclass: entity_id, entity_name, entity_type, explanation, query,
sources, model, grounded

EntityNotFoundError(Exception): entity_id not found in Neo4j

ExplanationService class:
- __init__(graph_retriever, hybrid_retriever, llm_client, prompt_builder)
- explain(entity_id, query, repository_id, depth, limit) -> ExplanationResult

### backend/schemas/explanation.py

ExplainRequest: query (optional), depth (1-5 default 2), limit (1-20 default 5)
SourceReferenceResponse: source, entity_id, entity_name, entity_type, file_path, score, chunk_id
ExplanationResponse: entity_id, entity_name, entity_type, explanation, query, sources, model, grounded

### backend/routers/explain.py

POST /explain/{entity_id}
Maps: EntityNotFoundError -> 404, LLMConfigError -> 503, LLMError -> 503, Exception -> 500

### backend/config.py additions

New settings: openrouter_api_key, openrouter_base_url, openrouter_model,
openrouter_max_tokens, openrouter_temperature, llm_configured property.

### backend/dependencies.py additions

get_llm_client() -> LLMClient
get_prompt_builder() -> PromptBuilder
get_explanation_service() -> ExplanationService

## Data Models

SourceReference fields:
- source: str ("graph" or "vector")
- entity_id: Optional[str]
- entity_name: Optional[str]
- entity_type: Optional[str]
- file_path: Optional[str]
- score: Optional[float]
- chunk_id: Optional[str]

ExplanationResult fields:
- entity_id: Optional[str]
- entity_name: Optional[str]
- entity_type: Optional[str]
- explanation: str
- query: str
- sources: List[SourceReference]
- model: str
- grounded: bool

## Correctness Properties

- Grounding: System prompt always instructs to use only supplied evidence.
- Entity resolution: EntityNotFoundError raised when entity_id not in Neo4j.
- Degraded mode: If Qdrant fails, graph-only context still used if available.
- Key safety: LLMClient never interpolates API key into error messages or logs.

## Error Handling

| Source | Exception | HTTP Status |
|---|---|---|
| Entity not in Neo4j | EntityNotFoundError | 404 |
| LLM key missing | LLMConfigError | 503 |
| LLM API failure | LLMError | 503 |
| Neo4j unavailable | From get_neo4j_client dep | 503 |
| Qdrant unavailable | Caught in service | 503 if fatal |
| Unexpected error | Exception | 500 |

## Testing Strategy

Unit tests (no external services):
- tests/unit/test_llm/test_llm_client.py
- tests/unit/test_llm/test_prompt_builder.py
- tests/unit/test_rag/test_explanation_service.py
- tests/unit/test_backend/test_explain_api.py

Integration tests (auto-skip without services):
- tests/integration/test_explain_integration.py
