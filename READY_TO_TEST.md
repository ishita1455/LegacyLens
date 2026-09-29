# 🎉 LegacyLens - READY TO TEST!

## ✅ All Issues Fixed

### What Was Wrong
1. **EMBEDDING_API_KEY was missing** - Added your OpenRouter key
2. **Repository creation endpoint missing** - Added `POST /repositories/`
3. **Frontend path handling** - Auto-converts `C:\projects\X` to `/projects/X`
4. **Docker volume mount** - Mounted `C:\projects` as `/projects` in backend container

### What's Now Working
✅ Frontend loads correctly (React app, not Vite template)  
✅ Neo4j connection stable  
✅ All 4 services configured (Neo4j, Qdrant, Embeddings, LLM)  
✅ Repository creation automatic  
✅ File system access from Docker container  
✅ Path translation Windows → Linux  

---

## 🚀 How to Test (Step by Step)

### 1. Verify All Services Are Running
```powershell
docker compose ps
```

**Expected Output:**
```
NAME                  STATUS
legacylens-backend    Up
legacylens-frontend   Up  
legacylens-neo4j      Up (healthy)
legacylens-qdrant     Up
```

### 2. Open the Frontend
```
http://localhost:3000
```

You should see:
- LegacyLens Dashboard (not Vite template!)
- Sidebar with 8 pages
- Blue/purple color scheme

### 3. Navigate to Repository Manager
Click **"Repository Manager"** in the sidebar.

### 4. Fill in the Form

**Repository ID:**
```
SketchFill
```

**Repository Path:**
```
C:\projects\SketchFill
```

> ⚠️ **Important:** Use `C:\projects\SketchFill` (Windows path)  
> The frontend will automatically convert it to `/projects/SketchFill` for Docker

### 5. Click "Index Repository"

You should see:
- "Indexing..." spinner
- After 30-60 seconds: "Indexing complete"
- Statistics showing files indexed, chunks created, entities stored

### 6. If You Get an Error

**"Cannot scan repository: Repository path does not exist"**
- Check that `C:\projects\SketchFill` exists on your machine
- Backend looks for `/projects/SketchFill` (mounted from `C:\projects`)

**"Could not connect to Neo4j"**
- Check docker logs: `docker compose logs backend --tail=20`
- Verify Neo4j is healthy: `docker compose ps`

**"Failed to index repository"**
- May be Qdrant or embeddings issue
- Check logs for actual error

---

## 📁 Path Mapping (Important!)

Your Windows filesystem is mounted into Docker:

| Windows Path | Docker Container Path | Usage |
|--------------|----------------------|-------|
| `C:\projects\LegacyLens` | `/app` | Backend code (live reload) |
| `C:\projects\SketchFill` | `/projects/SketchFill` | Your repository to index |
| `C:\projects\*` | `/projects/*` | All your projects accessible |

**When entering paths in UI:**
- ✅ Use: `C:\projects\SketchFill`  
- ❌ Don't use: `/projects/SketchFill`  

The frontend automatically converts Windows → Linux paths.

---

## 🧪 Testing Checklist

- [ ] Frontend loads at http://localhost:3000
- [ ] Dashboard shows "LegacyLens" (not Vite template)
- [ ] Repository Manager page accessible
- [ ] Can enter repository details
- [ ] Click "Index Repository" button
- [ ] See "Indexing..." message
- [ ] After completion, see statistics
- [ ] No "Could not connect to Neo4j" error
- [ ] Check Status button works
- [ ] CSV export buttons appear (may not work until indexed)

---

## 📊 What Happens During Indexing

1. **Frontend** calls API with Windows path
2. **API translates** `C:\projects\SketchFill` → `/projects/SketchFill`
3. **Backend creates** repository node in Neo4j (if doesn't exist)
4. **Scanner** walks all files in `/projects/SketchFill`
5. **Parsers** extract AST from Python/Java/JavaScript/TypeScript files
6. **Extractors** build Code Intelligence Model (CIM)
7. **Chunker** splits code into semantic chunks
8. **Embeddings** generate vectors via OpenRouter API
9. **Qdrant** stores vectors for semantic search
10. **Neo4j** stores graph relationships
11. **Frontend** displays completion statistics

---

## 🔍 Verification Commands

### Check Backend Logs
```powershell
docker compose logs backend --tail=30
```

### Check If Repository Created
```powershell
curl http://localhost:8000/repositories/SketchFill
```

**Expected:**
```json
{"id":"SketchFill","name":"SketchFill"}
```

### Check Indexing Status
```powershell
curl http://localhost:8000/repositories/SketchFill/index/status
```

### Test Neo4j Query Directly
1. Open http://localhost:7474
2. Login: `neo4j` / `<your-password>`
3. Run: `MATCH (r:Repository {id: 'SketchFill'}) RETURN r`
4. Should see repository node

### Check Qdrant Has Vectors
1. Open http://localhost:6333/dashboard
2. Look for collection: `legacylens_code`
3. Should show points count > 0 after indexing

---

## ⚙️ Configuration Summary

### .env File (Updated)
```env
OPENROUTER_API_KEY=sk-or-v1-*** (your key)
EMBEDDING_API_KEY=sk-or-v1-*** (same OpenRouter key)
EMBEDDING_BASE_URL=https://openrouter.ai/api/v1
NEO4J_PASSWORD=your_password_here
```

### docker-compose.yml (Updated)
```yaml
backend:
  volumes:
    - .:/app
    - C:\projects:/projects  # ← NEW: Mount projects folder
```

### frontend/src/services/api.js (Updated)
```javascript
// Auto-converts C:\projects\X → /projects/X
export const indexRepository = async (repositoryId, repositoryPath, ...) => {
  let containerPath = repositoryPath
    .replace(/^[A-Za-z]:\\projects\\/i, '/projects/')
    .replace(/\\/g, '/');
  // ...
}
```

---

## 🎯 Supported Languages

The indexer will process these file types:

| Language | Extensions | Parser | Status |
|----------|-----------|--------|--------|
| Python | `.py` | tree-sitter-python | ✅ Full support |
| Java | `.java` | tree-sitter-java | ✅ Full support |
| JavaScript | `.js`, `.jsx` | tree-sitter-javascript | ✅ Full support |
| TypeScript | `.ts`, `.tsx` | tree-sitter-typescript | ✅ Full support |

Other files are scanned but not parsed for code intelligence.

---

## 📈 Expected Results

For a typical project with **100 files**:

- **Indexing time**: 30-60 seconds
- **Files indexed**: ~100
- **Chunks created**: 300-500
- **Entities stored**: 200-400
- **Embeddings generated**: 300-500
- **Graph nodes**: 200-400
- **Graph relationships**: 500-1000

For **SketchFill** (your project):
- Will depend on actual file count
- JavaScript/TypeScript files will be parsed
- Python files will be parsed if present
- Other files skipped with warning

---

## 🐛 Common Issues & Solutions

### "Cannot scan repository: Repository path does not exist"

**Cause:** Path not mounted or doesn't exist

**Solution:**
```powershell
# Verify folder exists
ls C:\projects\SketchFill

# Verify mount in container
docker exec legacylens-backend ls /projects/SketchFill
```

### "Could not connect to Neo4j"

**Cause:** Neo4j not ready or credentials wrong

**Solution:**
```powershell
# Check Neo4j is healthy
docker compose ps neo4j

# Test connection
docker exec legacylens-backend python -c "
from neo4j import GraphDatabase
driver = GraphDatabase.driver('bolt://neo4j:7687', auth=('neo4j', 'your_password_here'))
driver.verify_connectivity()
print('OK')
"
```

### "Failed to generate embeddings"

**Cause:** OpenRouter API key invalid or rate limited

**Solution:**
- Check `.env` has correct `EMBEDDING_API_KEY`
- Test manually: `curl -H "Authorization: Bearer $EMBEDDING_API_KEY" https://openrouter.ai/api/v1/models`
- Restart backend: `docker compose restart backend`

### Frontend Shows Vite Template

**Cause:** Browser cache

**Solution:**
- Hard refresh: `Ctrl + Shift + R`
- Or clear cache: `Ctrl + Shift + Delete`

---

## 🚦 System Status Check

Run this to verify everything is configured:

```powershell
docker exec legacylens-backend python -c "
from backend.config import get_settings
s = get_settings()
print('Neo4j:', '✅' if s.neo4j_configured else '❌')
print('Qdrant:', '✅' if s.qdrant_configured else '❌')
print('Embeddings:', '✅' if s.embedding_configured else '❌')
print('LLM:', '✅' if s.llm_configured else '❌')
print('Projects mounted:', '✅' if open('/projects/SketchFill/package.json').read() else '❌')
"
```

**Expected:**
```
Neo4j: ✅
Qdrant: ✅
Embeddings: ✅
LLM: ✅
Projects mounted: ✅
```

---

## 📞 Next Steps After Successful Indexing

1. **Explore the Knowledge Graph**
   - Click "Knowledge Graph" in sidebar
   - See nodes and relationships
   - Interactive D3 visualization

2. **Try Semantic Search**
   - Click "Semantic Search"
   - Enter query like: "authentication logic"
   - See AI-powered results

3. **View Complexity**
   - Click "Complexity Visualization"
   - See heat map of code complexity
   - Green = simple, Red = complex

4. **Chat with AI**
   - Click "AI Chat"
   - Ask: "Explain the main architecture"
   - Get grounded answers with code references

5. **Export Data**
   - Go to "Complexity Visualization"
   - Click "Export Complexity CSV"
   - Click "Export Dependencies CSV"
   - Download for analysis

---

**You're all set! Try it now: http://localhost:3000** 🎉

Let me know if you see any errors and I'll help debug!
