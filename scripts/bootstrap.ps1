#Requires -Version 5.1
<#
    PulseAI — one-time developer bootstrap (Windows / PowerShell).

    Creates the backend virtual environment, installs Python and Node
    dependencies, and copies the .env templates if they do not exist yet.

    Usage:  pwsh -File scripts/bootstrap.ps1     (or)     .\scripts\bootstrap.ps1
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step($m) { Write-Host "`n=> $m" -ForegroundColor Cyan }
function Write-Ok($m)   { Write-Host "   OK  $m" -ForegroundColor Green }
function Write-Warn($m) { Write-Host "   !!  $m" -ForegroundColor Yellow }

Write-Step 'Checking prerequisites'
$py = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $py) { throw 'python was not found on PATH. Install Python 3.12 and re-run.' }
$pyVersion = (& python -c "import sys; print('.'.join(map(str, sys.version_info[:2])))").Trim()
if ($pyVersion -ne '3.12') { Write-Warn "Python $pyVersion detected; the project targets 3.12." }
else { Write-Ok "Python $pyVersion" }

if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'node was not found on PATH. Install Node.js 20+ and re-run.' }
Write-Ok "Node $((& node --version).Trim())"

if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
    Write-Warn 'pnpm not found — installing globally via npm.'
    & npm install -g pnpm
}
Write-Ok "pnpm $((& pnpm --version).Trim())"

Write-Step 'Creating the backend virtual environment (apps/api/.venv)'
if (-not (Test-Path 'apps/api/.venv')) { & python -m venv apps/api/.venv }
$venvPy = Join-Path $Root 'apps/api/.venv/Scripts/python.exe'
& $venvPy -m pip install --upgrade pip --quiet
Write-Ok 'virtualenv ready'

Write-Step 'Installing backend dependencies'
Push-Location 'apps/api'
& $venvPy -m pip install -e ".[dev]"
Pop-Location
Write-Ok 'backend dependencies installed'

Write-Step 'Installing frontend dependencies'
& pnpm install
Write-Ok 'frontend dependencies installed'

Write-Step 'Preparing environment files'
if (-not (Test-Path 'apps/api/.env')) {
    Copy-Item 'apps/api/.env.example' 'apps/api/.env'
    Write-Warn 'Created apps/api/.env — you MUST fill in DATABASE_URL and DIRECT_DATABASE_URL.'
} else { Write-Ok 'apps/api/.env already exists' }

if (-not (Test-Path 'apps/web/.env.local')) {
    Copy-Item 'apps/web/.env.example' 'apps/web/.env.local'
    Write-Ok 'Created apps/web/.env.local'
} else { Write-Ok 'apps/web/.env.local already exists' }

Write-Step 'Generating a JWT secret you can paste into apps/api/.env'
$secret = & $venvPy -c "import secrets; print(secrets.token_urlsafe(48))"
Write-Host "   JWT_SECRET_KEY=$secret" -ForegroundColor Magenta

Write-Host "`nBootstrap complete." -ForegroundColor Green
Write-Host "Next: put your Neon connection strings in apps/api/.env, then run:" -ForegroundColor Green
Write-Host "  .\scripts\migrate.ps1" -ForegroundColor White
Write-Host "  .\scripts\dev.ps1" -ForegroundColor White
