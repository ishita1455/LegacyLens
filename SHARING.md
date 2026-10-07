# Sharing LegacyLens with Friends

## What Your Friends Need to Do

### Prerequisites
1. **Docker Desktop** installed and **running**
2. That's it! (Python/Node not needed for Docker setup)

### One-Command Setup (Recommended)

```powershell
git clone <your-github-repo-url>
cd LegacyLens
.\setup.ps1
```

The setup script will guide them through everything.

### If They Have Issues

```powershell
# Run the diagnostic script
.\diagnose.ps1
```

This will check everything and show exactly what's wrong.

---

## Common Issues Your Friends Will Face

### 1. "N/A Everywhere" Problem

**Cause:** Environment variables not configured properly.

**Fix:**
1. Open `.env` file
2. Set `NEO4J_PASSWORD` to **any password** (must not be "your_password_here")
3. Restart: `docker compose down; docker compose up -d`

**Why it happens:**
- The default `.env.example` has placeholder values
- Neo4j rejects default password
- Data pipeline fails silently
- Frontend shows "N/A" because database is empty

### 2. "Repository Path Does Not Exist"

**Cause:** Docker can't access the directory.

**Fix:**
1. Docker Desktop → Settings → Resources → File Sharing
2. Add the drive letter (e.g., `C:\` or `D:\`)
3. Click Apply & Restart
4. Use absolute paths when adding repos: `C:\Users\...\repo`

### 3. "react-markdown Missing" Error

**Cause:** Frontend dependency not installed.

**Fix:**
```powershell
docker exec legacylens-frontend npm install react-markdown
```

Or rebuild frontend:
```powershell
docker compose up -d --build frontend
```

---

## What Works Without API Keys

✅ **Core Features (No API Key Needed):**
- Add repositories
- Index code (scan, parse, graph building)
- Browse files
- View knowledge graph
- See class/function relationships
- Navigate code structure

❌ **Requires API Keys:**
- Code explanations (LLM-powered)
- AI Chat
- Semantic search (requires embeddings)

**So your friends can test the app fully without spending money!**

---

## Testing Checklist for Friends

Share this checklist with them:

```
□ Docker Desktop is running
□ Ran .\setup.ps1 or manual setup
□ Can access http://localhost:3000
□ Can see Neo4j at http://localhost:7474 (username: neo4j, password: from .env)
□ Backend responds: curl http://localhost:8000/health
□ Added a test repository
□ Repository indexed successfully (shows files/chunks found)
□ Can see files in File Explorer
□ Can see graph in Knowledge Graph view
□ Statistics show numbers (not N/A)
```

---

## Files You Should Commit to GitHub

**Essential for friends:**
- ✅ `setup.ps1` - Automated setup
- ✅ `diagnose.ps1` - Troubleshooting
- ✅ `TROUBLESHOOTING.md` - Detailed guide
- ✅ `README.md` - Updated with Quick Start
- ✅ `.env.example` - Template with good comments
- ✅ `docker-compose.yml` - Already there
- ✅ All source code

**Never commit:**
- ❌ `.env` - Contains your passwords/API keys!
- ❌ `node_modules/`
- ❌ `venv/`
- ❌ `__pycache__/`

Your `.gitignore` should already handle these.

---

## Commit and Push

```powershell
# Stage the new files
git add setup.ps1 diagnose.ps1 TROUBLESHOOTING.md SHARING.md
git add README.md .env.example

# Commit
git commit -m "Add automated setup and troubleshooting guides for easy sharing"

# Push to GitHub
git push origin main
```

---

## What to Tell Your Friends

**Short Version:**

> "Hey! I built an AI-powered legacy code analyzer. To try it:
> 1. Install Docker Desktop and start it
> 2. Clone the repo: `git clone <url>`
> 3. Run: `.\setup.ps1`
> 
> The script will guide you through setup. Takes ~5 minutes.
> 
> If you hit issues, run `.\diagnose.ps1` to see what's wrong."

**Long Version (with features):**

> "Check out LegacyLens - it analyzes legacy codebases using:
> - Tree-sitter AST parsing
> - Neo4j knowledge graph (classes, functions, relationships)
> - Qdrant vector search
> - OpenRouter LLMs for code explanations
> 
> You can browse code, see call graphs, and ask questions about what code does.
> 
> **Setup:**
> 1. Docker Desktop running
> 2. `git clone <url> && cd LegacyLens`
> 3. `.\setup.ps1`
> 
> **Note:** LLM features need an API key (optional), but core features work without it."

---

## Estimated Costs (if they use API keys)

**For testing one medium repo (~10k lines):**
- Embeddings: ~$0.02
- Code explanations: ~$0.10 per query (depends on model)

**So less than $1 to fully test it!**

Recommend they:
1. Start without API keys (free, core features work)
2. Add OpenRouter key later if they want LLM features
3. Use `gpt-4o-mini` (cheapest) for testing

---

## Next Steps

After committing and pushing:

1. **Test it yourself first:**
   ```powershell
   # Full cleanup and fresh start
   docker compose down -v
   Remove-Item .env
   .\setup.ps1
   ```

2. **Send the GitHub link to friends**

3. **Be available for the first setup** - there will be questions!

4. **Common first-time issues:**
   - Docker not running → Script tells them
   - Forgot to set password → N/A everywhere
   - Path not accessible → Error message guides them

---

## FAQ for Friends

**Q: Do I need to know Python/Node?**
A: Nope! Everything runs in Docker.

**Q: Will this cost money?**
A: Core features are free. LLM features need API keys (~$0.10-1.00 for testing).

**Q: What if it doesn't work?**
A: Run `.\diagnose.ps1` and send me the output.

**Q: Can I index my company's private code?**
A: Yes! Everything runs locally, no data leaves your machine (unless you enable LLM features, which send code snippets to OpenRouter).

**Q: How do I stop it?**
A: `docker compose down`

**Q: How do I uninstall completely?**
A: `docker compose down -v` (removes all data) then delete the folder.

---

## Success Metrics

You'll know it's working when they can:
1. ✅ Add a repository 
2. ✅ See files in File Explorer
3. ✅ See nodes in Knowledge Graph
4. ✅ Click on a file and see its code
5. ✅ See statistics (not "N/A")

If they get this far, **it works!** 🎉

Everything else (LLM features) is optional bonus.
