$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "Docker Desktop is required. Install and start Docker Desktop, then run this launcher again."
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Error "Docker Desktop is installed but its engine is not running. Start Docker Desktop, then try again."
}

docker compose version *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Error "Docker Compose v2 is required. Update Docker Desktop, then try again."
}

Write-Host "Starting Northstar TSX Advisor..." -ForegroundColor Cyan
docker compose up -d --build
if ($LASTEXITCODE -ne 0) {
    Write-Error "Docker could not build or start Northstar. Review the Compose output above."
}

Write-Host "Waiting for the local application..."
$Ready = $false
for ($Attempt = 1; $Attempt -le 60; $Attempt++) {
    try {
        $Response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8787/api/v1/health" -TimeoutSec 2
        if ($Response.StatusCode -eq 200) { $Ready = $true; break }
    } catch {
        Start-Sleep -Seconds 2
    }
}

if (-not $Ready) {
    docker compose logs --tail 80 app
    Write-Error "Northstar did not become healthy. The latest application logs are shown above."
}

Write-Host "Northstar is ready at http://127.0.0.1:8787" -ForegroundColor Green
Start-Process "http://127.0.0.1:8787"
