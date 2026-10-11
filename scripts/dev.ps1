#Requires -Version 5.1
<#
    Salience — start the backend and frontend.

    Both processes run in their own window so Ctrl+C stops them individually,
    and both tee their output to logs\ so a crash leaves evidence. This window
    then waits until each service actually answers, and says plainly which one
    did not.

    A launcher that starts a process and walks away turns a startup crash into
    a silent failure in a window you are not looking at. That is precisely how
    "the API is down" becomes a ten-minute mystery.

    Usage:  .\scripts\dev.ps1
#>
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$Root = Get-RepoRoot
Set-Location $Root

$ApiUrl = 'http://127.0.0.1:8000/api/v1/health'
$WebUrl = 'http://localhost:3000'
$LogDir = Join-Path $Root 'logs'
$ApiLog = Join-Path $LogDir 'api.log'
$WebLog = Join-Path $LogDir 'web.log'

# ------------------------------------------------------------- preflight ----
Assert-Venv
Assert-EnvFile
# Catches a virtualenv built before a dependency was added, which would
# otherwise surface as a traceback in a window you are not looking at.
Assert-BackendDependencies
# Reports (M7) need Playwright's Chromium. Everything else runs without it, so
# this warns rather than stops.
if (-not (Test-ReportBrowser)) {
    Write-Warn 'Chromium for PDF reports is not installed; reports will fail until it is.'
    Write-Host '   Run: .\apps\api\.venv\Scripts\python.exe -m playwright install chromium' -ForegroundColor Yellow
}

if (-not (Test-Path 'node_modules')) {
    Stop-WithHint 'Frontend dependencies are not installed.' 'Run: pnpm install'
}

$busy = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    $proc = Get-Process -Id $busy[0].OwningProcess -ErrorAction SilentlyContinue
    Stop-WithHint "Port 8000 is already in use by $($proc.ProcessName) (pid $($busy[0].OwningProcess))." 'Close that window, or stop it with: Stop-Process -Id <pid>'
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
Remove-Item $ApiLog, $WebLog -ErrorAction SilentlyContinue

$shell = if (Get-Command pwsh -ErrorAction SilentlyContinue) { 'pwsh' } else { 'powershell' }

# --------------------------------------------------------------- launch ----
Write-Host 'Starting API  -> http://127.0.0.1:8000/docs' -ForegroundColor Cyan
Start-Process $shell -ArgumentList '-NoExit', '-Command', (
    "Set-Location '$Root\apps\api'; " +
    ".\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000 2>&1 | " +
    "Tee-Object -FilePath '$ApiLog'"
)

Write-Host 'Starting web  -> http://localhost:3000' -ForegroundColor Cyan
Start-Process $shell -ArgumentList '-NoExit', '-Command', (
    "Set-Location '$Root'; " +
    "pnpm --filter @salience/web dev 2>&1 | " +
    "Tee-Object -FilePath '$WebLog'"
)

# ---------------------------------------------------------------- verify ----
#
# The per-request timeout is deliberately generous, and that is a correction
# rather than a preference. The landing page is a Server Component that renders
# two API calls, one of which is the readiness check, which touches the database.
# On a managed database (ADR-014) that round trip is remote, so a three-second
# ceiling reports "web did not answer" about a stack that is answering perfectly
# well - the exact class of misleading diagnostic this script exists to prevent.
#
# The elapsed time is printed on success instead, so a slow start is visible as
# a number rather than fatal, and .\scripts\doctor.ps1 says where the time went.
function Wait-ForService {
    param(
        [string]$name,
        [string]$url,
        [int]$timeoutSeconds,
        [string]$logPath,
        [int]$requestTimeoutSeconds = 25
    )

    Write-Host "`nWaiting for $name ..." -NoNewline
    $deadline = (Get-Date).AddSeconds($timeoutSeconds)
    $stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec $requestTimeoutSeconds
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500) {
                $ms = [int]$stopwatch.Elapsed.TotalMilliseconds
                Write-Host " ready ($ms ms)" -ForegroundColor Green
                if ($ms -gt 5000) {
                    Write-Host "  $name answered, but slowly. Run .\scripts\doctor.ps1 - it times the database round trip." -ForegroundColor Yellow
                }
                return $true
            }
        } catch {
            Write-Host '.' -NoNewline
        }
        Start-Sleep -Milliseconds 900
    }

    Write-Host ' FAILED' -ForegroundColor Red
    Write-Host "  $name did not answer within $timeoutSeconds seconds." -ForegroundColor Red
    if (Test-Path $logPath) {
        Write-Host "  Last lines of $logPath :" -ForegroundColor Yellow
        Get-Content $logPath -Tail 25 | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }
    } else {
        Write-Host '  No log was written - the window may have failed before starting.' -ForegroundColor Yellow
    }
    return $false
}

# The API's liveness endpoint touches nothing, so it should answer instantly;
# a slow answer there is a real problem and should not be waited out quietly.
$apiOk = Wait-ForService -name 'API' -url $ApiUrl -timeoutSeconds 45 -logPath $ApiLog -requestTimeoutSeconds 5
$webOk = Wait-ForService -name 'web' -url $WebUrl -timeoutSeconds 120 -logPath $WebLog -requestTimeoutSeconds 25

Write-Host ''
if ($apiOk -and $webOk) {
    Write-Host 'Both services are up.' -ForegroundColor Green
    Write-Host "  App   $WebUrl"
    Write-Host '  Docs  http://127.0.0.1:8000/docs'
    Write-Host "`nLogs are teed to logs\api.log and logs\web.log." -ForegroundColor DarkGray
} else {
    Write-Host 'One or more services failed to start.' -ForegroundColor Red
    Write-Host '  Run .\scripts\doctor.ps1 for a full diagnostic report.' -ForegroundColor Yellow
    exit 1
}
