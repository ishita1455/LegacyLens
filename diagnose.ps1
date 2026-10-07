# LegacyLens Diagnostic Script
# Run this when things aren't working to get detailed status

$ErrorActionPreference = "Continue"

Write-Host "`n🔍 LegacyLens Diagnostic Report" -ForegroundColor Cyan
Write-Host "================================`n" -ForegroundColor Cyan

# Check 1: Docker
Write-Host "[1/8] Docker Status..." -ForegroundColor Yellow
try {
    $dockerInfo = docker ps --format "table {{.Names}}\t{{.Status}}" 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "✅ Docker is running" -ForegroundColor Green
        Write-Host "$dockerInfo`n"
    } else {
        Write-Host "❌ Docker is not running!" -ForegroundColor Red
        Write-Host "Start Docker Desktop and try again.`n" -ForegroundColor Yellow
        exit 1
    }
} catch {
    Write-Host "❌ Docker check failed: $_`n" -ForegroundColor Red
    exit 1
}

# Check 2: Container Health
Write-Host "[2/8] Container Health..." -ForegroundColor Yellow
$containers = @("legacylens-backend", "legacylens-frontend", "legacylens-neo4j", "legacylens-qdrant")
$allUp = $true
foreach ($container in $containers) {
    $status = docker inspect -f '{{.State.Status}}' $container 2>$null
    if ($status -eq "running") {
        Write-Host "  ✅ $container : running" -ForegroundColor Green
    } else {
        Write-Host "  ❌ $container : $status" -ForegroundColor Red
        $allUp = $false
    }
}
Write-Host ""

if (-not $allUp) {
    Write-Host "⚠️  Some containers are not running. Try: docker compose up -d`n" -ForegroundColor Yellow
}

# Check 3: .env file
Write-Host "[3/8] Environment Configuration..." -ForegroundColor Yellow
if (Test-Path ".env") {
    Write-Host "✅ .env file exists" -ForegroundColor Green
    
    $envContent = Get-Content ".env" -Raw
    $issues = @()
    
    if ($envContent -match "NEO4J_PASSWORD=your_password_here" -or $envContent -notmatch "NEO4J_PASSWORD=.+") {
        $issues += "NEO4J_PASSWORD not set properly"
    }
    
    if ($envContent -match "OPENROUTER_API_KEY=your_openrouter_api_key_here" -or $envContent -match "OPENROUTER_API_KEY=\s*$") {
        $issues += "OPENROUTER_API_KEY not configured (LLM features disabled)"
    }
    
    if ($envContent -match "EMBEDDING_API_KEY=\s*$" -or $envContent -notmatch "EMBEDDING_API_KEY=.+") {
        $issues += "EMBEDDING_API_KEY not configured (semantic search disabled)"
    }
    
    if ($issues.Count -gt 0) {
        foreach ($issue in $issues) {
            Write-Host "  ⚠️  $issue" -ForegroundColor Yellow
        }
    } else {
        Write-Host "  ✅ Configuration looks good" -ForegroundColor Green
    }
} else {
    Write-Host "❌ .env file missing! Run: Copy-Item .env.example .env" -ForegroundColor Red
}
Write-Host ""

# Check 4: Backend API
Write-Host "[4/8] Backend API..." -ForegroundColor Yellow
try {
    $health = Invoke-RestMethod -Uri "http://localhost:8000/health" -UseBasicParsing -TimeoutSec 5
    Write-Host "✅ Backend responding: $($health.status)" -ForegroundColor Green
} catch {
    Write-Host "❌ Backend not responding!" -ForegroundColor Red
    Write-Host "  Check logs: docker logs legacylens-backend --tail 20" -ForegroundColor Yellow
}
Write-Host ""

# Check 5: Neo4j Connection
Write-Host "[5/8] Neo4j Database..." -ForegroundColor Yellow
$neo4jPassword = (Select-String -Path ".env" -Pattern "NEO4J_PASSWORD=(.+)" -ErrorAction SilentlyContinue | ForEach-Object { $_.Matches.Groups[1].Value })
if ($neo4jPassword) {
    try {
        $neo4jTest = docker exec legacylens-neo4j cypher-shell -u neo4j -p $neo4jPassword "RETURN 1" 2>&1
        if ($neo4jTest -match "1") {
            Write-Host "✅ Neo4j connected" -ForegroundColor Green
            
            # Count nodes
            $nodeCount = docker exec legacylens-neo4j cypher-shell -u neo4j -p $neo4jPassword "MATCH (n) RETURN count(n) as count" 2>&1 | Select-String -Pattern '\d+'
            if ($nodeCount) {
                Write-Host "  📊 Total nodes: $($nodeCount.Matches.Value)" -ForegroundColor Cyan
            }
        } else {
            Write-Host "⚠️  Neo4j connection unclear" -ForegroundColor Yellow
        }
    } catch {
        Write-Host "❌ Neo4j connection failed: $_" -ForegroundColor Red
    }
} else {
    Write-Host "⚠️  Cannot test Neo4j - NEO4J_PASSWORD not found in .env" -ForegroundColor Yellow
}
Write-Host ""

# Check 6: Frontend
Write-Host "[6/8] Frontend..." -ForegroundColor Yellow
try {
    $frontend = Invoke-WebRequest -Uri "http://localhost:3000" -UseBasicParsing -TimeoutSec 5
    if ($frontend.StatusCode -eq 200) {
        Write-Host "✅ Frontend accessible at http://localhost:3000" -ForegroundColor Green
    }
} catch {
    Write-Host "❌ Frontend not accessible!" -ForegroundColor Red
    Write-Host "  Check logs: docker logs legacylens-frontend --tail 20" -ForegroundColor Yellow
}
Write-Host ""

# Check 7: API Endpoints
Write-Host "[7/8] API Endpoints..." -ForegroundColor Yellow
try {
    $repos = Invoke-RestMethod -Uri "http://localhost:8000/repositories" -UseBasicParsing -TimeoutSec 5
    Write-Host "✅ /repositories endpoint working - Found $($repos.Count) repositories" -ForegroundColor Green
} catch {
    Write-Host "⚠️  /repositories endpoint failed: $($_.Exception.Message)" -ForegroundColor Yellow
}
Write-Host ""

# Check 8: Common Issues
Write-Host "[8/8] Scanning for Common Issues..." -ForegroundColor Yellow
$backendLogs = docker logs legacylens-backend --tail 50 2>&1

if ($backendLogs -match "Cannot connect to Neo4j|Neo4j.*error") {
    Write-Host "  ⚠️  Neo4j connection issues detected in logs" -ForegroundColor Yellow
}

if ($backendLogs -match "OPENROUTER_API_KEY.*not set|OpenRouter.*error") {
    Write-Host "  ℹ️  OpenRouter API key not configured (expected if you haven't set it)" -ForegroundColor Cyan
}

if ($backendLogs -match "error|ERROR|exception|Exception") {
    Write-Host "  ⚠️  Errors found in backend logs - run: docker logs legacylens-backend" -ForegroundColor Yellow
}

Write-Host ""

# Summary
Write-Host "╔══════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "║  Diagnostic Summary                  ║" -ForegroundColor Cyan
Write-Host "╚══════════════════════════════════════╝`n" -ForegroundColor Cyan

Write-Host "📍 Useful Commands:" -ForegroundColor Yellow
Write-Host "   View all logs:     docker compose logs" -ForegroundColor White
Write-Host "   Backend logs:      docker logs legacylens-backend -f" -ForegroundColor White
Write-Host "   Restart all:       docker compose restart" -ForegroundColor White
Write-Host "   Stop all:          docker compose down" -ForegroundColor White
Write-Host "   Full reset:        docker compose down -v ; docker compose up -d --build`n" -ForegroundColor White

Write-Host "📚 Documentation:" -ForegroundColor Yellow
Write-Host "   Setup guide:       README.md" -ForegroundColor White
Write-Host "   Troubleshooting:   TROUBLESHOOTING.md" -ForegroundColor White
Write-Host "   API docs:          http://localhost:8000/docs`n" -ForegroundColor White

Write-Host "✅ Diagnostic complete!`n" -ForegroundColor Green
