# LegacyLens

🔍 **AI-powered platform for understanding legacy code** — combines static analysis, knowledge graphs, and LLMs to help you navigate complex codebases.

---

## ⚡ Quick Start (Windows)

**One-command setup:**

```powershell
# 1. Clone the repository
git clone <repo-url>
cd LegacyLens

# 2. Run the automated setup script
.\setup.ps1
```

The script will:
- ✅ Check Docker is running
- ✅ Create `.env` file from template
- ✅ Prompt for required passwords/API keys
- ✅ Build and start all containers
- ✅ Validate all services
- ✅ Open the app in your browser

**Manual setup:**

```powershell
# Copy environment template
Copy-Item .env.example .env

# Edit .env - set NEO4J_PASSWORD (required)
# OPENROUTER_API_KEY and EMBEDDING_API_KEY are optional

# Start Docker containers
docker compose up -d --build

# Wait 30 seconds for services to start
Start-Sleep -Seconds 30

# Open the app
Start-Process http://localhost:3000
```

**Troubleshooting:** See [TROUBLESHOOTING.md](./TROUBLESHOOTING.md) if you encounter issues.

---

## 📋 What You Need

- **Required:**
  - [Docker Desktop](https://www.docker.com/products/docker-desktop/) (must be running)
  - Set `NEO4J_PASSWORD` in `.env` (any secure password)

- **Optional (for LLM features):**
  - OpenRouter API key ([get one here](https://openrouter.ai)) → Set `OPENROUTER_API_KEY`
  - Embedding API key (can use same as OpenRouter) → Set `EMBEDDING_API_KEY`

**Note:** The app works without API keys — you can browse code, view graphs, and explore relationships. LLM features (explanations, AI chat) require API keys.

---

## Overview

LegacyLens is an AI-powered platform for understanding legacy software repositories. It combines static analysis (Tree-sitter / CIM extraction), a Neo4j knowledge graph, Qdrant vector search, and an OpenRouter-backed LLM to help developers navigate, explain, and reason about complex codebases.

### Complete Pipeline

```
Frontend → Backend → Indexing_Pipeline → Neo4j + Qdrant → Hybrid_Retriever → LLM_Service → Backend → Frontend
```

---

## Architecture

| Component | Port(s) | Docker Service Name | Description |
|---|---|---|---|
| Frontend | 3000 | legacylens-frontend | React UI — repository manager, knowledge graph explorer, semantic search, code explain |
| Backend | 8000 | legacylens-backend | FastAPI REST API — orchestrates indexing, retrieval, and LLM calls |
| Neo4j | 7474 / 7687 | legacylens-neo4j | Knowledge graph storing code structure (Repository, File, Class, Function, Method) and relationships (CONTAINS, DEFINES, CALLS, INHERITS) |
| Qdrant | 6333 | legacylens-qdrant | Vector store for semantic code embeddings, filtered by repository |
| EmbeddingClient | N/A | N/A | OpenAI-compatible embedding API client (configurable model and endpoint) |
| HybridRetriever | N/A | N/A | Orchestrates Qdrant vector search combined with Neo4j graph context enrichment |
| LLMService | N/A | N/A | OpenRouter-backed code explanation via Retrieval-Augmented Generation (RAG) |

---

## Quick Start

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (includes Docker Compose)
- Python 3.11+
- Node.js 18+

### 1. Clone and configure

```bash
git clone <repo-url>
cd LegacyLens
cp .env.example .env
# Edit .env and fill in EMBEDDING_API_KEY, OPENROUTER_API_KEY, NEO4J_PASSWORD
```

### 2. Docker setup

Start all four services (Neo4j, Qdrant, Backend, Frontend):

```bash
docker compose up -d
```

Tail the backend logs to confirm a clean startup:

```bash
docker compose logs backend
```

Stop containers (data volumes are preserved):

```bash
docker compose down
```

Stop containers **and** wipe all data volumes (full clean start):

```bash
docker compose down -v
```

### 3. Verify services

```bash
# Backend liveness check (expects HTTP 200, {"status": "ok"})
curl http://localhost:8000/health

# Neo4j connectivity check (expects HTTP 200 when Neo4j is up)
curl http://localhost:8000/health/neo4j

# Open the React UI in a browser
# http://localhost:3000
```

---

## Environment Variables

Copy `.env.example` to `.env` and fill in the values marked *(required)*. The table below describes every variable consumed by `backend/config.py`.

| Variable | Type | Default | Description |
|---|---|---|---|
| `NEO4J_URI` | string | `bolt://localhost:7687` | Bolt URI of the Neo4j instance (overridden to `bolt://neo4j:7687` inside Docker) |
| `NEO4J_USERNAME` | string | `neo4j` | Neo4j database username |
| `NEO4J_PASSWORD` | string | *(required)* | Neo4j database password — never commit this value |
| `NEO4J_DATABASE` | string | `neo4j` | Neo4j logical database name |
| `QDRANT_URL` | string | `http://localhost:6333` | Qdrant REST endpoint (overridden to `http://qdrant:6333` inside Docker) |
| `QDRANT_API_KEY` | string | *(empty)* | Qdrant Cloud API key; leave empty for a local Qdrant container |
| `QDRANT_COLLECTION` | string | `legacylens_code` | Qdrant collection name used to store semantic code chunks |
| `EMBEDDING_API_KEY` | string | *(required)* | API key for the embedding service (OpenAI or OpenAI-compatible) |
| `EMBEDDING_BASE_URL` | string | `https://api.openai.com/v1` | Base URL of the OpenAI-compatible embedding API |
| `EMBEDDING_MODEL` | string | `text-embedding-3-small` | Embedding model identifier |
| `EMBEDDING_DIMENSION` | int | `1536` | Embedding vector dimension — must match the chosen model |
| `OPENROUTER_API_KEY` | string | *(required)* | OpenRouter API key used for LLM code explanation calls |
| `OPENROUTER_BASE_URL` | string | `https://openrouter.ai/api/v1` | OpenRouter endpoint |
| `OPENROUTER_MODEL` | string | `openai/gpt-4o-mini` | LLM model identifier passed to OpenRouter |
| `OPENROUTER_MAX_TOKENS` | int | `1024` | Maximum tokens returned in a single LLM response |
| `OPENROUTER_TEMPERATURE` | float | `0.1` | Sampling temperature for LLM responses (lower = more deterministic) |

---

## Testing

LegacyLens has three test suites that run independently based on which services are available.

### Unit tests — no external services required

```bash
pytest tests/unit/ -v
```

All unit tests run entirely in-process with no Neo4j, Qdrant, or network calls.

### Integration tests — requires Neo4j or Qdrant

```bash
docker compose up -d neo4j qdrant
pytest tests/integration/ -v
```

Integration tests skip automatically when the required service is not reachable.

### E2E tests — full stack

```bash
docker compose up -d
pytest tests/e2e/ -v
```

The E2E suite covers the complete pipeline from HTTP endpoints down to Neo4j nodes and Qdrant vectors. Every test that depends on an external service applies a skip guard — when services are unavailable all E2E tests are **skipped**, not failed. Run the full suite at once to catch cross-component regressions:

```bash
pytest tests/unit/ tests/integration/ tests/e2e/ -v
```

---

## Troubleshooting

| Symptom | HTTP Status | Likely Cause | Fix |
|---|---|---|---|
| `GET /health/neo4j` returns `{"status": "unavailable"}` | 503 | Neo4j is not running or `NEO4J_URI` / `NEO4J_PASSWORD` is wrong | Run `docker compose up -d neo4j`; check `NEO4J_URI` and `NEO4J_PASSWORD` in `.env` |
| `POST /repositories/{id}/index` is rejected with a path validation message | 422 | `repository_path` is outside the Docker volume mount (`C:\projects`) | Use a path under `C:\projects` (mapped to `/projects` inside the container); update the `volumes` entry in `docker-compose.yml` if you need a different mount point |
| Indexing completes but `statistics.status` is `partial` and `statistics.errors` is non-empty | N/A | `EMBEDDING_API_KEY` is not set, is invalid, or has expired | Set a valid `EMBEDDING_API_KEY` in `.env` and restart the backend with `docker compose restart backend` |
| `GET /search/semantic` returns `503` | 503 | Qdrant is not running or `QDRANT_URL` is wrong | Run `docker compose up -d qdrant`; verify `QDRANT_URL` in `.env` matches the running container |
| `POST /explain/{entity_id}` returns `503` | 503 | `OPENROUTER_API_KEY` is missing or empty | Set `OPENROUTER_API_KEY` in `.env` and restart the backend with `docker compose restart backend` |
