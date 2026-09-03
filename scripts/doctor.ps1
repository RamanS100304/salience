#Requires -Version 5.1
<#
    Salience — environment diagnostic.

    Runs every startup step in order, captures the output of each, and writes a
    single redacted report to logs\doctor.log. Credentials are stripped before
    anything is written, so the log is safe to share.

    Usage:  .\scripts\doctor.ps1
#>
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$LogDir = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogPath = Join-Path $LogDir 'doctor.log'
Remove-Item $LogPath -ErrorAction SilentlyContinue

$VenvPython  = Join-Path $Root 'apps\api\.venv\Scripts\python.exe'
$VenvAlembic = Join-Path $Root 'apps\api\.venv\Scripts\alembic.exe'
$VenvUvicorn = Join-Path $Root 'apps\api\.venv\Scripts\uvicorn.exe'

function Redact([string]$text) {
    if ($null -eq $text) { return '' }
    # postgres://user:password@host  ->  postgres://***:***@host
    $text = $text -replace '://[^@/\s]+@', '://***:***@'
    # any long token that looks like a secret
    $text = $text -replace '(?i)(secret|password|token)\s*[=:]\s*\S+', '$1=***'
    return $text
}

function Write-Section([string]$title) {
    $line = "`n========== $title =========="
    Write-Host $line -ForegroundColor Cyan
    Add-Content -Path $LogPath -Value $line
}

function Write-Line([string]$text) {
    $clean = Redact $text
    Write-Host $clean
    Add-Content -Path $LogPath -Value $clean
}

function Invoke-Step([string]$title, [scriptblock]$block) {
    Write-Section $title
    try {
        $output = & $block 2>&1 | Out-String
        Write-Line $output.TrimEnd()
        Write-Line "exit code: $LASTEXITCODE"
    } catch {
        Write-Line "EXCEPTION: $($_.Exception.Message)"
        Write-Line ($_.ScriptStackTrace | Out-String)
    }
}

Write-Line "Salience doctor - $(Get-Date -Format o)"
Write-Line "root: $Root"

# ---------------------------------------------------------------- toolchain --
Invoke-Step 'toolchain' {
    "python:  $(& python --version 2>&1)"
    "node:    $(& node --version 2>&1)"
    "pnpm:    $(& pnpm --version 2>&1)"
    "venv py: $(if (Test-Path $VenvPython) { & $VenvPython --version 2>&1 } else { 'MISSING' })"
}

# ------------------------------------------------- backend dependency drift --
Invoke-Step 'backend dependencies' {
    if (Test-Path $VenvPython) {
        $probe = 'import argon2, jwt, fastapi, sqlalchemy, asyncpg, psycopg, alembic, structlog, pydantic_settings; print("all imports OK")'
        & $VenvPython -c $probe 2>&1
        if ($LASTEXITCODE -ne 0) {
            'MISSING PACKAGES - the virtualenv predates a dependency added to pyproject.toml.'
            'Fix: .\scripts\bootstrap.ps1'
        }
    } else { 'virtualenv missing' }
}

# ------------------------------------------------------------------- files --
Invoke-Step 'files' {
    foreach ($p in @('apps\api\.env', 'apps\web\.env.local', 'apps\api\.venv\Scripts\uvicorn.exe',
                     'node_modules', 'apps\web\node_modules')) {
        "$(if (Test-Path (Join-Path $Root $p)) { 'present' } else { 'MISSING ' })  $p"
    }
}

# --------------------------------------------------------------- port 8000 --
Invoke-Step 'port 8000' {
    $conns = Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue
    if ($conns) {
        foreach ($c in $conns) {
            $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
            "$($c.State)  pid=$($c.OwningProcess)  process=$($proc.ProcessName)"
        }
    } else { 'free - nothing is listening on 8000' }
}

# ------------------------------------------- import the app + probe the DB --
$Probe = Join-Path $env:TEMP 'salience_probe.py'
@'
import asyncio
import sys
import traceback


def section(name: str) -> None:
    print(f"\n-- {name} --", flush=True)


section("import application")
try:
    from app.main import create_app

    create_app()
    print("OK: application imported and constructed")
except Exception:
    traceback.print_exc()
    sys.exit(1)

section("settings")
from app.core.config import get_settings

s = get_settings()
print("environment      :", s.ENVIRONMENT)
print("ai_provider      :", s.AI_PROVIDER)
print("storage_backend  :", s.STORAGE_BACKEND)
print("cors_origins     :", s.CORS_ORIGINS)
print("runtime driver   :", s.DATABASE_URL.split("://")[0])
print("runtime pooled   :", "-pooler" in s.DATABASE_URL)
print("runtime query    :", "?" in s.DATABASE_URL)
print("alembic driver   :", s.DIRECT_DATABASE_URL.split("://")[0])
print("alembic pooled   :", "-pooler" in s.DIRECT_DATABASE_URL)

section("database connectivity")
from app.core.database import check_connection, dispose_engine


async def main() -> None:
    try:
        await check_connection()
        print("OK: SELECT 1 succeeded")
    except Exception:
        traceback.print_exc()
    finally:
        await dispose_engine()


asyncio.run(main())
print("\nprobe finished")
'@ | Set-Content -Path $Probe -Encoding UTF8

Invoke-Step 'application import + database probe' {
    Push-Location (Join-Path $Root 'apps\api')
    try { & $VenvPython $Probe 2>&1 } finally { Pop-Location }
}

# -------------------------------------------------------------- migrations --
Invoke-Step 'alembic current' {
    Push-Location (Join-Path $Root 'apps\api')
    try { & $VenvAlembic current 2>&1 } finally { Pop-Location }
}

Invoke-Step 'alembic heads' {
    Push-Location (Join-Path $Root 'apps\api')
    try { & $VenvAlembic heads 2>&1 } finally { Pop-Location }
}

# ----------------------------------------------------- uvicorn smoke test --
Write-Section 'uvicorn smoke test (8 seconds)'
$OutFile = Join-Path $env:TEMP 'salience_uvicorn_out.log'
$ErrFile = Join-Path $env:TEMP 'salience_uvicorn_err.log'
Remove-Item $OutFile, $ErrFile -ErrorAction SilentlyContinue

$proc = Start-Process -FilePath $VenvUvicorn `
    -ArgumentList 'app.main:app', '--host', '127.0.0.1', '--port', '8000' `
    -WorkingDirectory (Join-Path $Root 'apps\api') `
    -NoNewWindow -PassThru `
    -RedirectStandardOutput $OutFile -RedirectStandardError $ErrFile

Start-Sleep -Seconds 8

try {
    $resp = Invoke-WebRequest -Uri 'http://127.0.0.1:8000/api/v1/health' -UseBasicParsing -TimeoutSec 5
    Write-Line "GET /api/v1/health -> $($resp.StatusCode)"
    Write-Line $resp.Content
} catch {
    Write-Line "GET /api/v1/health FAILED: $($_.Exception.Message)"
}

if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 1

Write-Line "`n-- uvicorn stdout --"
Write-Line ((Get-Content $OutFile -ErrorAction SilentlyContinue) -join "`n")
Write-Line "`n-- uvicorn stderr --"
Write-Line ((Get-Content $ErrFile -ErrorAction SilentlyContinue) -join "`n")

Write-Section 'done'
Write-Line "Report written to: $LogPath"
Write-Host "`nSend me logs\doctor.log - credentials are already redacted." -ForegroundColor Green
