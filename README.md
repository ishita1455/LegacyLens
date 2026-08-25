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

## High-Level Development Phases

1. **Phase 1 – Project Setup**: Directory structure, configuration, tooling
2. **Phase 2 – Repository Ingestion**: Local repo loading, file discovery, language identification
3. **Phase 3 – AST Parsing & Static Analysis**: Tree-sitter parsing for Python and Java, structural extraction
4. **Phase 4 – Knowledge Graph Construction**: Neo4j graph of files, classes, functions, and relationships
5. **Phase 5 – Code Chunking & Embeddings**: Semantic chunking, embedding generation, Qdrant indexing
6. **Phase 6 – Hybrid Retrieval**: Graph + vector retrieval pipeline
7. **Phase 7 – LLM Generation**: OpenRouter-backed code explanation, business-rule extraction, change-impact analysis
8. **Phase 8 – Frontend**: React-based code viewer, dependency graph visualisation, and chat interface
9. **Phase 9 – Evaluation**: Benchmarking against direct LLM, vector RAG, graph RAG, and hybrid retrieval baselines
