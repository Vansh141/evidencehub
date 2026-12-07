<#
.SYNOPSIS
  EvidenceHub tasks for Windows without `make`. Same target names as the Makefile.

.EXAMPLE
  ./scripts/tasks.ps1 setup
  ./scripts/tasks.ps1 dev-api      # in one terminal
  ./scripts/tasks.ps1 dev-web      # in another
  ./scripts/tasks.ps1 test
#>
param(
  [Parameter(Position = 0)]
  [ValidateSet("help", "env", "setup", "up", "down", "logs", "dev-infra", "dev-api", "dev-worker", "dev-web",
    "migrate", "seed", "ingest", "models", "lint", "format", "typecheck", "test-unit", "test", "eval",
    "eval-full", "eval-db", "e2e", "ci")]
  [string]$Task = "help"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Py = Join-Path $Root ".venv\Scripts\python.exe"

function Invoke-Step([string]$File, [string[]]$Arguments) {
  & $File @Arguments
  if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $File $($Arguments -join ' ')" }
}

function Invoke-Task([string]$Name) {
  switch ($Name) {
    "help" {
      Get-Content $PSCommandPath | Select-String '^\s+"[a-z0-9-]+" \{' | ForEach-Object { $_.Line.Trim().Split('"')[1] }
    }
    "env" {
      if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Created .env from .env.example" }
    }
    "setup" {
      Invoke-Task env
      if (-not (Test-Path .venv)) { Invoke-Step "python" @("-m", "venv", ".venv") }
      Invoke-Step $Py @("-m", "pip", "install", "--upgrade", "pip")
      Invoke-Step $Py @("-m", "pip", "install", "-e", "apps/api[dev]")
      Invoke-Step $Py @("-m", "pip", "install", "--no-deps", "-e", "apps/worker")
      Invoke-Step "npm" @("install")
    }
    "up" { Invoke-Task env; Invoke-Step "docker" @("compose", "up", "--build", "-d") }
    "down" { Invoke-Step "docker" @("compose", "down") }
    "logs" { Invoke-Step "docker" @("compose", "logs", "-f", "--tail=100") }
    "dev-infra" { Invoke-Step "docker" @("compose", "up", "-d", "postgres", "redis") }
    "dev-api" { Invoke-Step $Py @("-m", "uvicorn", "evidencehub.main:app", "--reload", "--port", "8000") }
    "dev-worker" { Invoke-Step $Py @("-m", "evidencehub_worker") }
    "dev-web" { Invoke-Step "npm" @("run", "dev", "--workspace", "apps/web") }
    "migrate" { Invoke-Step $Py @("-m", "evidencehub.cli", "migrate") }
    "seed" { Invoke-Step $Py @("-m", "evidencehub.cli", "seed") }
    "ingest" { Invoke-Step $Py @("-m", "evidencehub.cli", "ingest-samples") }
    "models" { Invoke-Step $Py @("-m", "evidencehub.cli", "download-models") }
    "lint" {
      Invoke-Step $Py @("-m", "ruff", "check", "apps/api", "apps/worker", "scripts")
      Invoke-Step $Py @("-m", "ruff", "format", "--check", "apps/api", "apps/worker", "scripts")
      Invoke-Step "npm" @("run", "lint", "--workspace", "apps/web")
    }
    "format" {
      Invoke-Step $Py @("-m", "ruff", "format", "apps/api", "apps/worker", "scripts")
      Invoke-Step $Py @("-m", "ruff", "check", "--fix", "apps/api", "apps/worker", "scripts")
    }
    "typecheck" {
      Invoke-Step $Py @("-m", "mypy", "apps/api/src", "apps/worker/src")
      Invoke-Step "npm" @("run", "typecheck", "--workspace", "apps/web")
    }
    "test-unit" { Invoke-Step $Py @("-m", "pytest", "apps/api/tests", "-m", "not integration", "-q") }
    "test" { Invoke-Step $Py @("-m", "pytest", "apps/api/tests", "-q") }
    "eval" { Invoke-Step $Py @("-m", "evidencehub.evaluation", "--store", "memory", "--check-baseline") }
    "eval-full" { Invoke-Step $Py @("-m", "evidencehub.evaluation", "--store", "memory", "--mode", "full", "--check-baseline") }
    "eval-db" { Invoke-Step $Py @("-m", "evidencehub.evaluation", "--store", "postgres", "--check-baseline") }
    "e2e" { Invoke-Step "npm" @("run", "e2e") }
    "ci" { foreach ($t in "lint", "typecheck", "test", "eval") { Invoke-Task $t } }
  }
}

Invoke-Task $Task
