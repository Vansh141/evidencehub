<#
.SYNOPSIS
  Start EvidenceHub on this computer only (no Docker): database, API and website.

.DESCRIPTION
  Opens two PowerShell windows (API and website) and then the app in your browser.
  Close those windows to stop the app. Everything listens on 127.0.0.1 only.

.EXAMPLE
  ./scripts/start-local.ps1
  ./scripts/start-local.ps1 -WebPort 3000
#>
param([int]$WebPort = 3100, [int]$ApiPort = 8000)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { throw "Python environment missing. Run ./scripts/tasks.ps1 setup first." }

Write-Host "Starting local database..."
$urls = & $Py (Join-Path $Root "scripts\dev_postgres.py")
$db = $urls | Where-Object { $_ -match "/evidencehub$" } | Select-Object -First 1
if (-not $db) { throw "Could not start the local database." }

# Settings for this run only (inherited by the two windows below).
$env:DATABASE_URL = $db
$env:QUEUE_BACKEND = "inline"   # no Redis needed: documents are processed inside the API
$env:REDIS_URL = ""
$env:LOG_JSON = "false"
$env:PYTHONIOENCODING = "utf-8"
$env:CORS_ORIGINS = "http://localhost:$WebPort"
$env:NEXT_PUBLIC_API_URL = "http://localhost:$ApiPort"

Write-Host "Starting API on http://localhost:$ApiPort ..."
Start-Process powershell -WorkingDirectory $Root -ArgumentList @(
  "-NoExit", "-Command",
  "`$host.UI.RawUI.WindowTitle = 'EvidenceHub API'; & '$Py' -m uvicorn evidencehub.main:app --host 127.0.0.1 --port $ApiPort"
)

Write-Host "Starting website on http://localhost:$WebPort ..."
Start-Process powershell -WorkingDirectory $Root -ArgumentList @(
  "-NoExit", "-Command",
  "`$host.UI.RawUI.WindowTitle = 'EvidenceHub Web'; npm run dev --workspace apps/web -- --port $WebPort"
)

# Wait for the website, then open it.
for ($i = 0; $i -lt 60; $i++) {
  try { Invoke-WebRequest "http://localhost:$WebPort/login" -UseBasicParsing -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 2 }
}
Start-Process "http://localhost:$WebPort"
Write-Host "EvidenceHub is running: http://localhost:$WebPort  (sign in: admin@example.com / demo-password-123)"
