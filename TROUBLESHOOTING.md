# LegacyLens Troubleshooting Guide

## Problem: "N/A" Showing Everywhere After Indexing

### Symptoms
- Repository indexing shows "files found" and "chunks created"
- But all data fields show "N/A" in the UI
- File explorer empty
- Graph visualization empty
- Statistics show 0

### Root Cause
The indexing pipeline is running but data isn't being stored in Neo4j/Qdrant due to:
1. Missing or invalid environment variables
2. Docker containers can't connect to each other
3. API keys are placeholder values

---

## Quick Diagnostic Commands

### 1. Check if Docker containers are healthy
```powershell
docker ps
```
All containers should show "Up" status.

### 2. Check Neo4j connection
```powershell
docker exec legacylens-neo4j cypher-shell -u neo4j -p your_password_here "RETURN 1"
```
Should return `1`.

### 3. Check if data exists in Neo4j
```powershell
docker exec legacylens-neo4j cypher-shell -u neo4j -p your_password_here "MATCH (n) RETURN count(n)"
```
Should return a number > 0 after indexing.

### 4. Check backend logs
```powershell
docker logs legacylens-backend --tail 50
```
Look for errors like:
- `Failed to connect to Neo4j`
- `OpenRouter API key invalid`
- `Qdrant connection failed`

### 5. Test backend API directly
```powershell
curl http://localhost:8000/health
curl http://localhost:8000/graph/entities
```

---

## Fix #1: Environment Variables

### Step 1: Copy the example file
```powershell
Copy-Item .env.example .env
```

### Step 2: Edit `.env` file
Open `.env` and set:

```env
# Required - Set a strong password
NEO4J_PASSWORD=your_secure_password_here

# Optional - Only needed for LLM features (explanations, chat)
OPENROUTER_API_KEY=your_api_key_here

# Optional - Only if you want embeddings (can skip for testing)
EMBEDDING_API_KEY=your_api_key_here
```

**Important:**
- `NEO4J_PASSWORD` must be set and match in `.env`
- `OPENROUTER_API_KEY` is optional but without it LLM features won't work
- `EMBEDDING_API_KEY` can be same as `OPENROUTER_API_KEY`

### Step 3: Restart containers
```powershell
docker compose down
docker compose up -d --build
```

---

## Fix #2: Path Issues (Windows specific)

### Symptom
Error: `Repository path does not exist: /mnt/c/...`

### Solution
1. Make sure Docker Desktop has C:\ drive shared:
   - Open Docker Desktop → Settings → Resources → File Sharing
   - Add `C:\` to the list
   - Click Apply & Restart

2. Use absolute Windows paths when adding repositories:
   - ✅ `C:\Users\daksh\repos\myproject`
   - ✅ `C:\projects\LegacyLens`
   - ✅ `D:\work\legacy-code`
   - ❌ `repos\myproject` (relative paths won't work)

---

## Fix #3: Check Neo4j Data After Indexing

After indexing a repository, verify data was stored:

```powershell
# Replace YOUR_REPO_ID with your actual repository ID
docker exec legacylens-neo4j cypher-shell -u neo4j -p your_password_here "MATCH (r:Repository {id: 'YOUR_REPO_ID'})-[:CONTAINS]->(f:File) RETURN count(f)"
```

If this returns `0`, the graph wasn't built properly.

---

## Fix #4: Frontend Not Updating

### Hard refresh the browser
Press `Ctrl + F5` to clear cached frontend code.

### Check frontend logs
Open browser DevTools (F12) → Console tab
Look for:
- `Failed to fetch` - backend isn't running
- `404` errors - API endpoints missing
- `CORS` errors - check `VITE_API_BASE_URL`

---

## Fix #5: Complete Reset

If nothing works, **nuclear option** - delete everything and start fresh:

```powershell
# Stop containers
docker compose down -v

# Remove all data volumes (WARNING: deletes all indexed data!)
docker volume rm legacylens_neo4j_data legacylens_neo4j_logs legacylens_qdrant_data

# Rebuild from scratch
docker compose up -d --build

# Wait for health checks (30 seconds)
Start-Sleep -Seconds 30

# Open app
Start-Process http://localhost:3000
```

---

## Common Errors Explained

### Error: `Cannot connect to Neo4j`
**Cause:** Neo4j container isn't running or password is wrong.
**Fix:** Check `docker logs legacylens-neo4j` and verify `NEO4J_PASSWORD` in `.env`.

### Error: `OpenRouter API key invalid`
**Cause:** API key is missing or wrong.
**Fix:** Get API key from https://openrouter.ai and add to `.env`.

### Error: `Repository path does not exist`
**Cause:** Docker can't access that Windows path.
**Fix:** Share the drive in Docker Desktop settings.

### Error: `Entity type field missing`
**Cause:** Old frontend code cached in browser.
**Fix:** Hard refresh with `Ctrl + F5`.

---

## Still Not Working?

### Enable debug logging
Edit `docker-compose.yml`, add to backend environment:
```yaml
environment:
  LOG_LEVEL: DEBUG
```

Restart and check logs:
```powershell
docker compose down
docker compose up -d
docker logs legacylens-backend -f
```

### Check what's actually in the database
```powershell
# Connect to Neo4j browser
# Open: http://localhost:7474
# Username: neo4j
# Password: (from your .env file)
# Run: MATCH (n) RETURN n LIMIT 25
```

---

## Getting Help

When reporting issues, include:
1. Output of `docker ps`
2. Output of `docker logs legacylens-backend --tail 50`
3. Output of `curl http://localhost:8000/health`
4. Your OS (Windows/Mac/Linux)
5. Screenshot of browser console (F12)
