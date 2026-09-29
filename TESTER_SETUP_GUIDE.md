# LegacyLens - Tester Setup Guide

## 📋 Overview

Welcome to the LegacyLens testing team! This guide will walk you through setting up LegacyLens on your local machine for testing and evaluation.

**What is LegacyLens?**
LegacyLens is an AI-powered platform that helps developers understand legacy codebases through:
- Static code analysis (AST parsing)
- Knowledge graph relationships (Neo4j)
- Semantic search (Qdrant vector database)
- AI-powered explanations (OpenRouter LLM)

---

## 🎯 Prerequisites

Before you begin, ensure you have:

### Required Software
- **Python 3.10+** - [Download](https://www.python.org/downloads/)
- **Node.js 18+** - [Download](https://nodejs.org/)
- **Docker Desktop** - [Download](https://www.docker.com/products/docker-desktop/) **← MUST BE RUNNING!**
- **Git** - [Download](https://git-scm.com/downloads)

### Required API Keys
You'll need ONE of these for embeddings:
1. **OpenRouter API Key** (if it supports embeddings) - [Get it here](https://openrouter.ai/)
2. **OpenAI API Key** - [Get it here](https://platform.openai.com/api-keys) (~$5 for testing)

**Cost Estimate**: ~$0.50-2.00 for a full testing session

---

## 🚀 Quick Start (5 Minutes)

### Step 1: Start Docker Desktop

**IMPORTANT:** Before running any commands, make sure Docker Desktop is running!

1. Open Docker Desktop application
2. Wait for it to show "Docker Desktop is running"
3. Check the system tray - Docker icon should be present

### Step 2: Configure Environment Variables

```bash
# Copy the example file
cp .env.example .env

# Edit .env with your favorite editor
notepad .env
```

**Required settings in `.env`:**

```env
# OpenRouter (for AI explanations)
OPENROUTER_API_KEY=sk-or-v1-YOUR_KEY_HERE
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=openai/gpt-4o-mini

# Neo4j (use these defaults for local Docker)
NEO4J_URI=bolt://localhost:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=test_password_123  # CHANGE THIS!
NEO4J_DATABASE=neo4j

# Qdrant (use these defaults for local Docker)
QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=  # Leave empty for local
QDRANT_COLLECTION=legacylens_code

# Embeddings (try OpenRouter first, then OpenAI if needed)
EMBEDDING_API_KEY=sk-or-v1-YOUR_KEY_HERE  # Or OpenAI key
EMBEDDING_BASE_URL=https://openrouter.ai/api/v1
EMBEDDING_MODEL=openai/text-embedding-3-small
EMBEDDING_DIMENSION=1536
```

### Step 3: Build and Start All Services

```bash
# Build images first (first time only)
docker compose build

# Start all services
docker compose up -d
```

**Wait 30-60 seconds** for all services to start.

### Step 4: Verify Everything is Running

```bash
# Check running containers
docker ps

# You should see 4 containers:
# - legacylens-neo4j
# - legacylens-qdrant
# - legacylens-backend
# - legacylens-frontend
```

Open these URLs in your browser:

| Service | URL | Expected Result |
|---------|-----|-----------------|
| **Frontend** | http://localhost:3000 | LegacyLens UI loads |
| **Backend API** | http://localhost:8000/docs | Swagger UI loads |
| **Neo4j Browser** | http://localhost:7474 | Neo4j login screen |
| **Qdrant Dashboard** | http://localhost:6333/dashboard | Qdrant dashboard |

**If everything loads ✅ You're ready to test!**

---

## 🧪 Testing Scenarios

### Test 1: Health Checks (2 minutes)

**Goal**: Verify all services are communicating

```bash
# Test backend health
curl http://localhost:8000/health

# Expected: {"status": "ok"}

# Test Neo4j connection
curl http://localhost:8000/health/neo4j

# Expected: {"status": "ok", "neo4j": "connected"}
```

**✅ Pass Criteria**: Both endpoints return 200 OK

---

### Test 2: Index a Sample Repository (5 minutes)

**Goal**: Test the full indexing pipeline

```bash
# Create a small test repository first
mkdir -p test-repo/src
cat > test-repo/src/calculator.py << 'EOF'
def add(a, b):
    """Add two numbers."""
    return a + b

def multiply(a, b):
    """Multiply two numbers."""
    result = a * b
    return result

class Calculator:
    def calculate(self, x, y, operation):
        if operation == "add":
            return add(x, y)
        elif operation == "multiply":
            return multiply(x, y)
        return 0
EOF

# Index the repository (replace with absolute path)
curl -X POST http://localhost:8000/repositories/test_repo_id/index \
  -H "Content-Type: application/json" \
  -d "{\"repository_path\": \"C:/projects/LegacyLens/test-repo\"}"
```

**✅ Pass Criteria**: Returns "completed" status with chunks_indexed > 0

---

### Test 3: Frontend UI Navigation (10 minutes)

Visit each page and verify functionality:

1. **Dashboard** (http://localhost:3000)
   - Check stats display
   - Verify architecture flow diagram

2. **Code Explorer** (http://localhost:3000/code-explorer)
   - File tree navigation
   - Code viewer with syntax highlighting

3. **Knowledge Graph** (http://localhost:3000/knowledge-graph)
   - Interactive graph visualization
   - Click nodes to see relationships

4. **Semantic Search** (http://localhost:3000/semantic-search)
   - Search for code
   - View results with scores

5. **Impact Analysis** (http://localhost:3000/impact-analysis)
   - Select entity
   - View impact categories

6. **AI Chat** (http://localhost:3000/ai-chat)
   - Send messages
   - See grounded context

---

## 🐛 Common Issues & Solutions

### Issue: "Docker Desktop is not running"

**Solution**:
1. Open Docker Desktop application
2. Wait for it to fully start
3. Try `docker ps` to verify it's running
4. Then run `docker compose up -d` again

---

### Issue: Port already in use

**Symptoms**: Error about port 3000, 8000, 7474, etc.

**Solution**:
```bash
# Check what's using the port
netstat -ano | findstr "3000"

# Stop the conflicting service or change ports in docker-compose.yml
```

---

### Issue: "Build failed" or "No such image"

**Solution**:
```bash
# Rebuild from scratch
docker compose down
docker compose build --no-cache
docker compose up -d
```

---

### Issue: Frontend shows blank page

**Solution**:
```bash
# Check frontend logs
docker logs legacylens-frontend

# If you see errors, rebuild:
docker compose up -d --build frontend
```

---

## 📝 Bug Report Template

```markdown
## Bug Report

**Environment:**
- OS: Windows/Mac/Linux
- Docker version: 
- Browser: 

**Steps to Reproduce:**
1. 
2. 
3. 

**Expected Behavior:**


**Actual Behavior:**


**Logs:**
(Run: docker logs legacylens-backend)

**Severity:** Critical / High / Medium / Low
```

---

## 🆘 Getting Help

**Useful Commands:**
```bash
# View logs
docker logs legacylens-backend
docker logs legacylens-frontend
docker logs legacylens-neo4j

# Restart services
docker compose restart

# Stop everything
docker compose down

# Start fresh (DELETES DATA!)
docker compose down -v
docker compose build
docker compose up -d
```

---

## ✅ Testing Checklist

- [ ] Docker Desktop is running
- [ ] All 4 containers are up (`docker ps`)
- [ ] Frontend loads at http://localhost:3000
- [ ] Backend API accessible at http://localhost:8000/docs
- [ ] Can navigate all 6 pages
- [ ] Health checks return OK
- [ ] Can index a test repository
- [ ] Documented any bugs found

---

**Thank you for testing LegacyLens!** 🎉
