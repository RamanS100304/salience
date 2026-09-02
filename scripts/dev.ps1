#Requires -Version 5.1
<#
    PulseAI — start the backend and frontend.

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
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$ApiUrl = 'http://127.0.0.1:8000/api/v1/health'
$WebUrl = 'http://localhost:3000'
$LogDir = Join-Path $Root 'logs'
$ApiLog = Join-Path $LogDir 'api.log'
$WebLog = Join-Path $LogDir 'web.log'

function Fail($message, $hint) {
    Write-Host "`n  $message" -ForegroundColor Red
    if ($hint) { Write-Host "  $hint" -ForegroundColor Yellow }
    exit 1
}

# ------------------------------------------------------------- preflight ----
if (-not (Test-Path 'apps\api\.venv\Scripts\uvicorn.exe')) {
    Fail 'Backend virtualenv is missing.' 'Run: .\scripts\bootstrap.ps1'
}
if (-not (Test-Path 'apps\api\.env')) {
    Fail 'apps\api\.env is missing.' 'Copy apps\api\.env.example and fill in your Neon URLs (docs\SETUP.md section 3).'
}
if (-not (Test-Path 'node_modules')) {
    Fail 'Frontend dependencies are not installed.' 'Run: pnpm install'
}

$busy = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    $proc = Get-Process -Id $busy[0].OwningProcess -ErrorAction SilentlyContinue
    Fail "Port 8000 is already in use by $($proc.ProcessName) (pid $($busy[0].OwningProcess))." 'Close that window, or stop it with: Stop-Process -Id <pid>'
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
    "pnpm --filter @pulseai/web dev 2>&1 | " +
    "Tee-Object -FilePath '$WebLog'"
)

# ---------------------------------------------------------------- verify ----
function Wait-ForService([string]$name, [string]$url, [int]$timeoutSeconds, [string]$logPath) {
    Write-Host "`nWaiting for $name ..." -NoNewline
    $deadline = (Get-Date).AddSeconds($timeoutSeconds)

    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500) {
                Write-Host " ready" -ForegroundColor Green
                return $true
            }
        } catch {
            Write-Host '.' -NoNewline
        }
        Start-Sleep -Milliseconds 900
    }

    Write-Host " FAILED" -ForegroundColor Red
    Write-Host "  $name did not answer within $timeoutSeconds seconds." -ForegroundColor Red
    if (Test-Path $logPath) {
        Write-Host "  Last lines of $logPath :" -ForegroundColor Yellow
        Get-Content $logPath -Tail 25 | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }
    } else {
        Write-Host "  No log was written - the window may have failed before starting." -ForegroundColor Yellow
    }
    return $false
}

$apiOk = Wait-ForService 'API' $ApiUrl 45 $ApiLog
$webOk = Wait-ForService 'web' $WebUrl 90 $WebLog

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
