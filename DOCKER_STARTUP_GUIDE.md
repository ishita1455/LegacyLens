# LegacyLens Docker Startup Guide

## Prerequisites Checklist

- [x] Python virtual environment created and activated
- [x] Dependencies installed via `uv pip install -r requirements.txt`
- [x] `.env` file configured with API keys
- [ ] **Docker Desktop running** ⬅️ YOU ARE HERE

## Step-by-Step Startup

### 1. Start Docker Desktop (Windows)

**Option A: Via Start Menu**
1. Press Windows key
2. Type "Docker Desktop"
3. Click the Docker Desktop application
4. Wait for Docker to fully start (whale icon in system tray will stop animating)

**Option B: Via Command**
```powershell
Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
```

**Verify Docker is Running:**
```powershell
docker --version
docker ps
```

You should see:
```
Docker version 24.x.x, build xxxxx
CONTAINER ID   IMAGE     COMMAND   CREATED   STATUS    PORTS     NAMES
```

### 2. Build Docker Images (First Time Only)

This downloads base images and builds your containers (~5-10 minutes):

```powershell
docker compose build
```

**Expected Output:**
```
[+] Building 234.5s (34/34) FINISHED
 => [backend] ...
 => [frontend] ...
Successfully tagged legacylens-backend:latest
Successfully tagged legacylens-frontend:latest
```

### 3. Start All Services

```powershell
docker compose up -d
```

**Expected Output:**
```
[+] Running 6/6
 ✔ Network legacylens_default       Created
 ✔ Volume "legacylens_neo4j_data"   Created
 ✔ Volume "legacylens_qdrant_data"  Created
 ✔ Container legacylens-neo4j       Started
 ✔ Container legacylens-qdrant      Started
 ✔ Container legacylens-backend     Started
 ✔ Container legacylens-frontend    Started
```

### 4. Verify Services Are Healthy

Wait 30-60 seconds for services to initialize, then check:

```powershell
docker compose ps
```

**Healthy Output:**
```
NAME                   IMAGE               STATUS          PORTS
legacylens-backend     legacylens-backend  Up 45 seconds   0.0.0.0:8000->8000/tcp
legacylens-frontend    legacylens-frontend Up 45 seconds   0.0.0.0:3000->3000/tcp
legacylens-neo4j       neo4j:5             Up 50 seconds   0.0.0.0:7474->7474/tcp, 0.0.0.0:7687->7687/tcp
legacylens-qdrant      qdrant/qdrant:v1.9  Up 50 seconds   0.0.0.0:6333-6334->6333-6334/tcp
```

**Check Logs if Issues:**
```powershell
# All services
docker compose logs

# Specific service
docker compose logs backend
docker compose logs frontend
docker compose logs neo4j
docker compose logs qdrant
```

### 5. Access the Application

Open your browser and navigate to:

- **Frontend UI**: http://localhost:3000
- **Backend API Docs**: http://localhost:8000/docs
- **Neo4j Browser**: http://localhost:7474 (credentials from `.env`)
- **Qdrant Dashboard**: http://localhost:6333/dashboard

## Service Architecture

```
┌─────────────────────┐
│   Browser           │
│   localhost:3000    │
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│   Frontend (React)  │
│   Vite Dev Server   │
│   Port 3000         │
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│   Backend (FastAPI) │
│   Uvicorn Server    │
│   Port 8000         │
└─────┬──────────┬────┘
      │          │
      ▼          ▼
┌─────────┐  ┌──────────┐
│ Neo4j   │  │ Qdrant   │
│ Port    │  │ Port     │
│ 7687    │  │ 6333     │
└─────────┘  └──────────┘
```

## Common Issues & Solutions

### Issue: "Docker daemon is not running"

**Cause:** Docker Desktop hasn't fully started.

**Solution:**
1. Check system tray for Docker whale icon
2. Right-click → "Restart Docker Desktop"
3. Wait 1-2 minutes
4. Retry `docker ps`

### Issue: "Port 8000 is already in use"

**Cause:** Another service is using the port.

**Solution:**
```powershell
# Find process using port 8000
netstat -ano | findstr :8000

# Kill process (replace PID with actual process ID)
taskkill /PID <PID> /F

# Or change port in docker-compose.yml
# ports: "8001:8000"
```

### Issue: "neo4j unhealthy" or "qdrant unhealthy"

**Cause:** Services need more time to initialize.

**Solution:**
```powershell
# Wait 30 more seconds, then check
docker compose ps

# View detailed logs
docker compose logs neo4j
docker compose logs qdrant

# Restart specific service
docker compose restart neo4j
```

### Issue: Frontend shows "Cannot connect to backend"

**Cause:** Backend not fully started or environment variable misconfigured.

**Solution:**
```powershell
# Check backend logs
docker compose logs backend

# Verify backend is accessible
curl http://localhost:8000/health

# Restart backend
docker compose restart backend
```

### Issue: "EMBEDDING_API_KEY is not set" warning

**Cause:** Using OpenRouter for both LLM and embeddings.

**Solution:**
If you're using OpenRouter for embeddings, update `.env`:
```env
EMBEDDING_API_KEY=<your-openrouter-key>
EMBEDDING_BASE_URL=https://openrouter.ai/api/v1
EMBEDDING_MODEL=openai/text-embedding-3-small
```

Then restart:
```powershell
docker compose restart backend
```

## Useful Docker Commands

### View Running Containers
```powershell
docker compose ps
```

### View Logs (Live Stream)
```powershell
docker compose logs -f
docker compose logs -f backend  # Specific service
```

### Stop All Services
```powershell
docker compose down
```

### Stop and Remove Volumes (Fresh Start)
```powershell
docker compose down -v
```

### Rebuild After Code Changes
```powershell
docker compose up -d --build
```

### Enter Container Shell
```powershell
docker exec -it legacylens-backend bash
docker exec -it legacylens-frontend sh
```

### Check Resource Usage
```powershell
docker stats
```

## Testing the Application

Once all services are healthy:

### 1. Test Health Endpoint
```powershell
curl http://localhost:8000/health
```

**Expected:**
```json
{"status": "healthy", "neo4j": true, "qdrant": true}
```

### 2. Upload a Repository

Navigate to http://localhost:3000/repository-manager and:
1. Fill in repository details
2. Click "Upload Repository"
3. Monitor indexing progress

### 3. Run Automated Tests
```powershell
# Activate venv if not already
.\venv\Scripts\Activate.ps1

# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=analyzer --cov=backend
```

## What Each Service Does

### Neo4j (Graph Database)
- **Purpose:** Stores code relationships (calls, imports, inheritance)
- **Why Local:** 10-100x faster than cloud, free, full control
- **Memory:** 2GB heap + 1GB pagecache (configurable in docker-compose.yml)
- **Data:** Persisted in Docker volume `neo4j_data`

### Qdrant (Vector Store)
- **Purpose:** Semantic code search via embeddings
- **Why Local:** No API costs, faster search, data privacy
- **Storage:** Persisted in Docker volume `qdrant_data`
- **Collections:** Auto-created on first repository index

### Backend (FastAPI)
- **Purpose:** REST API for all operations
- **Endpoints:** 6 routers (health, repositories, graph, retrieval, explain, export)
- **Hot Reload:** Code changes automatically reload in dev mode

### Frontend (React + Vite)
- **Purpose:** Web UI for repository management and visualization
- **Pages:** 8 pages including upload, code explorer, graph viz, complexity heat map
- **Hot Reload:** Changes reflect instantly in browser

## Next Steps After Startup

1. **Verify All Services:** Check `docker compose ps` - all should be "Up"
2. **Access Frontend:** http://localhost:3000
3. **Upload Test Repo:** Use Repository Manager page
4. **Explore Features:**
   - Code Explorer (Monaco editor)
   - Knowledge Graph (D3 visualization)
   - Complexity Heat Map
   - Semantic Search
   - AI Chat with RAG
5. **Export Data:** Test CSV exports from Complexity page
6. **Run Tests:** Execute `pytest tests/ -v` to verify functionality

## Performance Expectations

- **Repository Indexing:** 1,000 files ≈ 2-5 minutes
- **Semantic Search:** <200ms for most queries
- **Graph Queries:** <100ms for traversals up to 5 hops
- **LLM Explanations:** 2-5 seconds (depends on OpenRouter)

## When to Restart Services

- After changing `.env` file → `docker compose restart backend`
- After code changes → `docker compose up -d --build`
- After Neo4j/Qdrant config changes → `docker compose restart <service>`
- Fresh start → `docker compose down -v && docker compose up -d`

## Getting Help

If stuck, collect diagnostics:

```powershell
# System info
docker --version
docker compose version

# Service status
docker compose ps

# Recent logs (last 100 lines per service)
docker compose logs --tail=100

# Resource usage
docker stats --no-stream
```

Save output to a file:
```powershell
docker compose logs > docker-logs.txt
```

---

**You're now ready to start Docker Desktop and launch LegacyLens! 🚀**
