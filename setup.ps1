# LegacyLens Setup Script
# Automates environment setup and validation

$ErrorActionPreference = "Continue"

Write-Host "🚀 LegacyLens Setup Script" -ForegroundColor Cyan
Write-Host "============================`n" -ForegroundColor Cyan

# Step 1: Check Docker
Write-Host "✓ Checking Docker..." -ForegroundColor Yellow
try {
    docker ps | Out-Null
    Write-Host "  ✅ Docker is running`n" -ForegroundColor Green
} catch {
    Write-Host "  ❌ Docker is not running!" -ForegroundColor Red
    Write-Host "  Please start Docker Desktop and run this script again.`n" -ForegroundColor Red
    exit 1
}

# Step 2: Check if .env exists
Write-Host "✓ Checking .env file..." -ForegroundColor Yellow
if (!(Test-Path ".env")) {
    Write-Host "  ⚠️  .env file not found. Creating from .env.example..." -ForegroundColor Yellow
    Copy-Item ".env.example" ".env"
    Write-Host "  ✅ Created .env file`n" -ForegroundColor Green
    
    Write-Host "  📝 IMPORTANT: Edit .env and set your passwords/API keys:`n" -ForegroundColor Cyan
    Write-Host "     1. NEO4J_PASSWORD - Set a secure password (REQUIRED)" -ForegroundColor White
    Write-Host "     2. OPENROUTER_API_KEY - Get from https://openrouter.ai (optional)" -ForegroundColor White
    Write-Host "     3. EMBEDDING_API_KEY - Can be same as OPENROUTER_API_KEY (optional)`n" -ForegroundColor White
    
    $continue = Read-Host "Press Enter after editing .env, or 'q' to quit"
    if ($continue -eq "q") { exit 0 }
} else {
    Write-Host "  ✅ .env file exists`n" -ForegroundColor Green
}

# Step 3: Validate .env values
Write-Host "✓ Validating .env configuration..." -ForegroundColor Yellow
$envContent = Get-Content ".env" -Raw
$warnings = @()

if ($envContent -match "NEO4J_PASSWORD=your_password_here" -or $envContent -notmatch "NEO4J_PASSWORD=.+") {
    $warnings += "NEO4J_PASSWORD is not set or using default value"
}

if ($envContent -match "OPENROUTER_API_KEY=your_openrouter_api_key_here" -or $envContent -match "OPENROUTER_API_KEY=\s*$") {
    $warnings += "OPENROUTER_API_KEY not configured (LLM features will be disabled)"
}

if ($warnings.Count -gt 0) {
    Write-Host "  ⚠️  Configuration warnings:" -ForegroundColor Yellow
    foreach ($warning in $warnings) {
        Write-Host "     - $warning" -ForegroundColor Yellow
    }
    Write-Host ""
    $continue = Read-Host "Continue anyway? (y/n)"
    if ($continue -ne "y") { exit 0 }
} else {
    Write-Host "  ✅ Configuration looks good`n" -ForegroundColor Green
}

# Step 4: Stop existing containers
Write-Host "✓ Stopping existing containers..." -ForegroundColor Yellow
docker compose down 2>&1 | Out-Null
Write-Host "  ✅ Cleaned up old containers`n" -ForegroundColor Green

# Step 5: Build and start containers
Write-Host "✓ Building and starting containers..." -ForegroundColor Yellow
Write-Host "  This may take 2-5 minutes on first run...`n" -ForegroundColor Cyan
docker compose up -d --build

if ($LASTEXITCODE -ne 0) {
    Write-Host "  ❌ Failed to start containers!" -ForegroundColor Red
    Write-Host "  Check error messages above or run: docker compose logs`n" -ForegroundColor Red
    exit 1
}

Write-Host "  ✅ Containers started`n" -ForegroundColor Green

# Step 6: Wait for services to be ready
Write-Host "✓ Waiting for services to be ready..." -ForegroundColor Yellow
Write-Host "  This takes about 30 seconds...`n" -ForegroundColor Cyan

Start-Sleep -Seconds 10

for ($i = 1; $i -le 6; $i++) {
    Write-Host "  [$i/6] Waiting for backend..." -NoNewline
    try {
        $response = Invoke-WebRequest -Uri "http://localhost:8000/health" -UseBasicParsing -TimeoutSec 5 2>$null
        if ($response.StatusCode -eq 200) {
            Write-Host " ✅" -ForegroundColor Green
            break
        }
    } catch {
        Write-Host " ⏳" -ForegroundColor Yellow
        Start-Sleep -Seconds 5
    }
}

# Step 7: Validate services
Write-Host "`n✓ Validating services..." -ForegroundColor Yellow

# Check backend
try {
    $health = Invoke-RestMethod -Uri "http://localhost:8000/health" -UseBasicParsing
    Write-Host "  ✅ Backend API: $($health.status)" -ForegroundColor Green
} catch {
    Write-Host "  ❌ Backend API not responding" -ForegroundColor Red
    Write-Host "  Run: docker logs legacylens-backend --tail 20`n" -ForegroundColor Yellow
    exit 1
}

# Check Neo4j
$neo4jPassword = (Select-String -Path ".env" -Pattern "NEO4J_PASSWORD=(.+)" | ForEach-Object { $_.Matches.Groups[1].Value })
try {
    $neo4jTest = docker exec legacylens-neo4j cypher-shell -u neo4j -p $neo4jPassword "RETURN 1" 2>&1
    if ($neo4jTest -match "1") {
        Write-Host "  ✅ Neo4j database: Connected" -ForegroundColor Green
    } else {
        Write-Host "  ⚠️  Neo4j: Connection test unclear" -ForegroundColor Yellow
    }
} catch {
    Write-Host "  ⚠️  Neo4j: Could not verify (may still work)" -ForegroundColor Yellow
}

# Check frontend
try {
    $frontend = Invoke-WebRequest -Uri "http://localhost:3000" -UseBasicParsing -TimeoutSec 5
    if ($frontend.StatusCode -eq 200) {
        Write-Host "  ✅ Frontend: Running" -ForegroundColor Green
    }
} catch {
    Write-Host "  ⚠️  Frontend: Not ready yet (may need more time)" -ForegroundColor Yellow
}

# Step 8: Final instructions
Write-Host "`n╔════════════════════════════════════════╗" -ForegroundColor Green
Write-Host "║  ✅ LegacyLens is ready!              ║" -ForegroundColor Green
Write-Host "╚════════════════════════════════════════╝`n" -ForegroundColor Green

Write-Host "📍 Open the app: http://localhost:3000" -ForegroundColor Cyan
Write-Host "📍 API docs: http://localhost:8000/docs" -ForegroundColor Cyan
Write-Host "📍 Neo4j browser: http://localhost:7474" -ForegroundColor Cyan
Write-Host "`n🔧 Useful commands:" -ForegroundColor Yellow
Write-Host "   View logs:    docker logs legacylens-backend -f" -ForegroundColor White
Write-Host "   Stop app:     docker compose down" -ForegroundColor White
Write-Host "   Restart:      docker compose restart" -ForegroundColor White
Write-Host "   Troubleshoot: See TROUBLESHOOTING.md`n" -ForegroundColor White

# Open browser
$openBrowser = Read-Host "Open browser now? (y/n)"
if ($openBrowser -eq "y") {
    Start-Process "http://localhost:3000"
}

Write-Host "`n🎉 Setup complete!`n" -ForegroundColor Green
