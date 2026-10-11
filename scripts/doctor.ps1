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
        # No quotes and no parentheses inside the probe. Windows PowerShell 5.1
        # rewrites the arguments of a native call, and the print("...") that used
        # to be here reached python with its quotes stripped - so python raised
        # SyntaxError and this step reported MISSING PACKAGES against a
        # virtualenv that was complete. A diagnostic that invents failures is
        # worse than no diagnostic. The exit code is the whole signal; the same
        # probe string is used by Assert-BackendDependencies in _common.ps1.
        $probe = 'import argon2, jwt, fastapi, sqlalchemy, asyncpg, psycopg, alembic, structlog, pydantic_settings, tzdata, jinja2, playwright'
        $output = & $VenvPython -c $probe 2>&1
        if ($LASTEXITCODE -eq 0) {
            'all imports OK'
        } else {
            $output
            'MISSING PACKAGES - the virtualenv predates a dependency added to pyproject.toml.'
            'Fix: .\scripts\bootstrap.ps1'
        }
    } else { 'virtualenv missing' }
}

# ------------------------------------------------------- report browser --
Invoke-Step 'report browser (M7)' {
    if (Test-Path $VenvPython) {
        $output = & $VenvPython -m app.reporting.check 2>&1
        $output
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
import statistics
import time

from sqlalchemy.sql import text

from app.core.database import check_connection, dispose_engine, get_engine


def redact(url: str) -> str:
    """The host and database name, never the credential in front of them."""
    after_scheme = url.split("://", 1)[-1]
    return after_scheme.split("@", 1)[-1] if "@" in after_scheme else after_scheme


def verdict(median_ms: float) -> str:
    if median_ms < 5:
        return "local - a query costs nothing"
    if median_ms < 40:
        return "same region - healthy for a managed database"
    if median_ms < 120:
        return "same continent - noticeable, still workable"
    if median_ms < 400:
        return "different continent - every page pays this several times over"
    return "very far away - this alone explains multi-second pages"


async def main() -> None:
    try:
        await check_connection()
        print("OK: SELECT 1 succeeded")
    except Exception:
        traceback.print_exc()
        await dispose_engine()
        return

    # Why this section exists. Every request that touches the database is at
    # least one network round trip to a managed host (ADR-014), and a request
    # that runs N statements pays it N times. When pages take seconds while the
    # endpoints that touch nothing answer in under a millisecond, this is the
    # number that says why - and it is the difference between "the code is slow"
    # and "the database is far away".
    section("database round-trip latency")
    print("endpoint         :", redact(s.DATABASE_URL))

    engine = get_engine()
    try:
        # Disposed first so the connection below is genuinely new, rather than
        # one the readiness check above already opened and left in the pool.
        await engine.dispose()

        started = time.perf_counter()
        async with engine.connect() as connection:
            connect_ms = (time.perf_counter() - started) * 1000
            print(f"open connection  : {connect_ms:9.1f} ms   TCP + TLS + auth + type warm-up")

            samples = []
            for _ in range(10):
                at = time.perf_counter()
                await connection.execute(text("SELECT 1"))
                samples.append((time.perf_counter() - at) * 1000)

        median = statistics.median(samples)
        print(
            f"SELECT 1         : {min(samples):9.1f} ms min"
            f"  {median:9.1f} ms median"
            f"  {max(samples):9.1f} ms max"
        )

        pooled = []
        for _ in range(5):
            at = time.perf_counter()
            async with engine.connect() as pooled_connection:
                await pooled_connection.execute(text("SELECT 1"))
            pooled.append((time.perf_counter() - at) * 1000)
        print(
            f"pooled checkout  : {statistics.median(pooled):9.1f} ms median"
            "   one statement; a recently used connection is not probed (ADR-042)"
        )

        print()
        print("verdict          :", verdict(median))
        print()
        print("A request that runs N statements costs roughly N times the median")
        print("above. GET /auth/me runs a handful; a list endpoint runs more. If")
        print("the median is in the hundreds of milliseconds, the Neon project is")
        print("in a distant region and that is the whole story - see docs/SETUP.md.")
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
