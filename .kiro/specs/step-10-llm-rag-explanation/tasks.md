# Implementation Plan

## Task Dependencies

Task 1 (LLM Client) must be done before Task 2 (Prompt Builder).
Tasks 1-2 must be done before Task 3 (ExplanationService).
Task 4 (Schemas) is independent.
Task 5 (Router) needs Tasks 3 and 4.
Task 6 (Wiring) needs Task 5.
Task 7 (Tests) needs all previous tasks.
Task 8 (Integration + Docs) needs Task 7.

## Implementation Overview

New source directories:
- analyzer/llm/ - OpenRouter LLM client and prompt builder
- analyzer/rag/ - RAG orchestration service
- backend/schemas/explanation.py - Pydantic request/response models
- backend/routers/explain.py - POST /explain/{entity_id}
- tests/unit/test_llm/ - LLM client and prompt builder unit tests
- tests/unit/test_rag/ - RAG service unit tests

Modified files:
- backend/config.py - Add OpenRouter settings
- backend/dependencies.py - Add LLM/explanation dependency functions
- backend/main.py - Register explain router
- .env.example - Document new env vars
- README.md - Add Step 10 section

## Tasks

- [x] 1. Create analyzer/llm/__init__.py and analyzer/llm/client.py with
         LLMConfig, LLMClient, LLMConfigError, LLMError

- [x] 2. Create analyzer/llm/prompt_builder.py with PromptBuilder

- [x] 3. Create analyzer/rag/__init__.py and analyzer/rag/explanation_service.py
         with SourceReference, ExplanationResult, ExplanationService,
         EntityNotFoundError

- [x] 4. Create backend/schemas/explanation.py with ExplainRequest,
         SourceReferenceResponse, ExplanationResponse

- [x] 5. Create backend/routers/explain.py with POST /explain/{entity_id}

- [x] 6. Update backend/config.py with OpenRouter settings and llm_configured
         Update backend/dependencies.py with get_llm_client, get_prompt_builder,
         get_explanation_service
         Update backend/main.py to register the explain router
         Update .env.example with new variables

- [~] 7. Create tests/unit/test_llm/__init__.py
         Create tests/unit/test_llm/test_llm_client.py
         Create tests/unit/test_llm/test_prompt_builder.py
         Create tests/unit/test_rag/__init__.py
         Create tests/unit/test_rag/test_explanation_service.py
         Create tests/unit/test_backend/test_explain_api.py

- [~] 8. Create tests/integration/test_explain_integration.py
         Update README.md with Step 10 section
         Run full test suite and verify 514+ tests pass

## Notes

- The openai package (1.59.9) is already in requirements.txt and supports
  custom base_url for OpenRouter - no new packages needed.
- OPENROUTER_API_KEY is already in .env.example but not yet wired into
  backend/config.py - Task 6 adds it.
- All unit tests must pass without any real database, vector store, or API key.
- Do not modify any existing tests.
