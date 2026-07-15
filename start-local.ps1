$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Python = Join-Path $Backend "venv\Scripts\python.exe"
$Data = Join-Path $Root "data"
$Static = Join-Path $Backend "static\index.html"

if (-not (Test-Path $Python)) {
    Write-Error "Northstar's local Python runtime is missing. Run the supported Docker version or install the backend requirements first."
}
if (-not (Test-Path $Static)) {
    Write-Error "The local dashboard files are missing. Rebuild the frontend before using native mode."
}

New-Item -ItemType Directory -Force -Path $Data | Out-Null
$env:STORAGE_BACKEND = "sqlite"
$env:SQLITE_PATH = Join-Path $Data "northstar.db"
$env:VAULT_PATH = Join-Path $Data "questrade-vault.json"

try {
    $existing = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8787/api/v1/health" -TimeoutSec 2
    if ($existing.StatusCode -eq 200) {
        Start-Process "http://127.0.0.1:8787"
        exit 0
    }
} catch { }

$log = Join-Path $Data "northstar-local.log"
$errorLog = Join-Path $Data "northstar-local-error.log"
$process = Start-Process -FilePath $Python -ArgumentList @("-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8787", "--no-access-log") -WorkingDirectory $Backend -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError $errorLog -PassThru

for ($attempt = 1; $attempt -le 45; $attempt++) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8787/api/v1/health" -TimeoutSec 2
        if ($response.StatusCode -eq 200) {
            Write-Host "Northstar is ready at http://127.0.0.1:8787" -ForegroundColor Green
            Start-Process "http://127.0.0.1:8787"
            exit 0
        }
    } catch { Start-Sleep -Seconds 1 }
}

if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force }
Get-Content $errorLog -Tail 80 -ErrorAction SilentlyContinue
Write-Error "Northstar did not become healthy."
