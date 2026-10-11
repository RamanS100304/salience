<#
    Shared helpers for the Salience scripts.

    Dot-source with:  . "$PSScriptRoot\_common.ps1"

    ------------------------------------------------------------------------
    The one thing to understand before changing anything here
    ------------------------------------------------------------------------
    Windows PowerShell 5.1 turns *any* output a native command writes to stderr
    into a terminating error when $ErrorActionPreference is 'Stop'. Not a
    failure — any output at all. Alembic writes its INFO log to stderr, pip
    writes warnings there, and a Python traceback goes there by definition.

    So under EAP='Stop' a perfectly successful `alembic upgrade head` aborts the
    script, and a probe that is *expected* to fail takes the whole script down
    with it before it can act on the result.

    Every native command therefore runs through Invoke-Checked or
    Test-NativeExitCode, both of which drop to EAP='Continue' for the duration
    of the call and judge success by $LASTEXITCODE alone — the only signal that
    actually means what it says. PowerShell 7 does not have this behaviour, so
    the wrapper is also what keeps these scripts behaving identically on both.
#>

function Get-RepoRoot {
    return Split-Path -Parent $PSScriptRoot
}

function Get-VenvPython {
    return Join-Path (Get-RepoRoot) 'apps\api\.venv\Scripts\python.exe'
}

function Get-VenvExecutable([string]$Name) {
    return Join-Path (Get-RepoRoot) "apps\api\.venv\Scripts\$Name"
}

function Write-Step($message) { Write-Host "`n=> $message" -ForegroundColor Cyan }
function Write-Ok($message) { Write-Host "   OK  $message" -ForegroundColor Green }
function Write-Warn($message) { Write-Host "   !!  $message" -ForegroundColor Yellow }

function Stop-WithHint($message, $hint) {
    Write-Host "`n  $message" -ForegroundColor Red
    if ($hint) { Write-Host "  $hint" -ForegroundColor Yellow }
    exit 1
}

<#
    Run a native command, show its output, and return its exit code.

    Never throws: stderr is treated as output, because for most command line
    tools that is exactly what it is.
#>
function Invoke-Native {
    param(
        [Parameter(Mandatory)] [string] $Command,
        [string[]] $Arguments = @(),
        [switch] $Quiet
    )

    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    # Cleared so a command that never launches cannot be mistaken for a success
    # left behind by the previous one.
    $global:LASTEXITCODE = $null
    try {
        if ($Quiet) {
            & $Command @Arguments 2>&1 | Out-Null
        } else {
            # Written with Write-Host rather than emitted, so the command's
            # output does not become this function's return value.
            & $Command @Arguments 2>&1 | ForEach-Object { Write-Host $_ }
        }
    } catch {
        # The executable could not be launched at all (missing, not on PATH,
        # not executable). Nothing ran, so there is no exit code to report.
        Write-Host "   $Command could not be run: $($_.Exception.Message)" -ForegroundColor Red
        return 127
    } finally {
        $ErrorActionPreference = $previous
    }

    if ($null -eq $LASTEXITCODE) { return 127 }
    return $LASTEXITCODE
}

<# Run a native command and stop the script if it fails. #>
function Invoke-Checked {
    param(
        [Parameter(Mandatory)] [string] $Description,
        [Parameter(Mandatory)] [string] $Command,
        [string[]] $Arguments = @(),
        [switch] $Quiet
    )

    $code = Invoke-Native -Command $Command -Arguments $Arguments -Quiet:$Quiet
    if ($code -ne 0) {
        Stop-WithHint "$Description failed (exit code $code)." 'The output above shows why.'
    }
}

<#
    Run a native command and return its stdout as a single trimmed string.

    Error output is dropped rather than merged, so a tool that chats on stderr
    (pip, npm, and most version banners) cannot contaminate the value or, under
    Windows PowerShell 5.1, abort the script. Returns '' if the command could
    not be run at all; check $LASTEXITCODE afterwards when that matters.
#>
function Get-NativeOutput {
    param(
        [Parameter(Mandatory)] [string] $Command,
        [string[]] $Arguments = @()
    )

    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = $null
    try {
        $lines = & $Command @Arguments 2>&1 |
            Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] }
    } catch {
        return ''
    } finally {
        $ErrorActionPreference = $previous
    }

    if ($null -eq $lines) { return '' }
    return (($lines | ForEach-Object { [string]$_ }) -join "`n").Trim()
}

<# Run a native command silently and return its exit code, for probing. #>
function Test-NativeExitCode {
    param(
        [Parameter(Mandatory)] [string] $Command,
        [string[]] $Arguments = @()
    )
    return (Invoke-Native -Command $Command -Arguments $Arguments -Quiet)
}

function Assert-Venv {
    if (-not (Test-Path (Get-VenvPython))) {
        Stop-WithHint 'The backend virtual environment is missing.' 'Run: .\scripts\bootstrap.ps1'
    }
}

function Assert-EnvFile {
    if (-not (Test-Path (Join-Path (Get-RepoRoot) 'apps\api\.env'))) {
        Stop-WithHint 'apps\api\.env is missing.' 'Copy apps\api\.env.example and fill in your Neon URLs (docs\SETUP.md section 3).'
    }
}

<#
    Verify the virtualenv has the packages the current code imports, and install
    them if not.

    Adding a dependency to pyproject.toml does nothing to an environment built
    before it. Without this the failure surfaces as a ModuleNotFoundError from
    deep inside the application, which reads like broken code rather than a
    stale environment — and installing the package globally does not help,
    because the scripts run the virtualenv's own interpreter.
#>
function Assert-BackendDependencies {
    $probe = 'import argon2, jwt, fastapi, sqlalchemy, asyncpg, psycopg, alembic, structlog, pydantic_settings, tzdata, jinja2, playwright'

    if ((Test-NativeExitCode -Command (Get-VenvPython) -Arguments @('-c', $probe)) -eq 0) {
        return
    }

    Write-Warn 'The virtual environment is missing packages the code needs.'
    Write-Host '   Installing them now...' -ForegroundColor Yellow

    Push-Location (Join-Path (Get-RepoRoot) 'apps\api')
    try {
        Invoke-Checked -Description 'Installing backend dependencies' `
            -Command (Get-VenvPython) `
            -Arguments @('-m', 'pip', 'install', '-e', '.[dev]', '--quiet') `
            -Quiet
    } finally { Pop-Location }

    if ((Test-NativeExitCode -Command (Get-VenvPython) -Arguments @('-c', $probe)) -ne 0) {
        Stop-WithHint 'Dependencies are still missing after installing.' 'Run .\scripts\bootstrap.ps1 and read the output.'
    }
    Write-Ok 'dependencies brought up to date'
}

<#
    Whether Playwright's Chromium is installed, which PDF reports need (M7).

    Asked through a Python module rather than a -c probe: Windows PowerShell 5.1
    strips quotes from a native call's arguments, and a probe with a string in
    it then fails on a machine that is fine. The exit code is the whole signal.
    Never fatal: everything but reports works without it.
#>
function Test-ReportBrowser {
    return ((Test-NativeExitCode -Command (Get-VenvPython) -Arguments @('-m', 'app.reporting.check')) -eq 0)
}
