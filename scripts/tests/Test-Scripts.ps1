#Requires -Version 5.1
<#
    Static checks over every Salience PowerShell script.

    1. It parses.
    2. It does not call a native command directly while $ErrorActionPreference
       is 'Stop', because Windows PowerShell 5.1 turns any stderr output from
       such a call into a terminating error - see the header of _common.ps1.

    Usage:  .\scripts\tests\Test-Scripts.ps1
#>
$ErrorActionPreference = 'Stop'

$ScriptsDir = Split-Path -Parent $PSScriptRoot
$script:Failures = 0

# _common.ps1 is where the guarded wrappers are implemented, so it is the one
# file that must invoke native commands directly. doctor.ps1 runs under
# 'Continue' from its first line and captures every step deliberately.
$UnguardedByDesign = @('_common.ps1', 'doctor.ps1')

foreach ($file in Get-ChildItem -Path $ScriptsDir -Filter '*.ps1' -File | Sort-Object Name) {
    $errors = $null
    $tokens = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile(
        $file.FullName, [ref]$tokens, [ref]$errors)

    if ($errors) {
        Write-Host "  FAIL  $($file.Name) does not parse" -ForegroundColor Red
        foreach ($e in $errors) {
            Write-Host "          line $($e.Extent.StartLineNumber): $($e.Message)" -ForegroundColor Red
        }
        $script:Failures++
        continue
    }

    if ($UnguardedByDesign -contains $file.Name) {
        Write-Host "  pass  $($file.Name) parses (native-call check waived)" -ForegroundColor Green
        continue
    }

    # A native command invoked as a command element that is not one of our
    # helpers, and not a PowerShell cmdlet or function.
    $commands = $ast.FindAll(
        { param($node) $node -is [System.Management.Automation.Language.CommandAst] }, $true)

    $offenders = @()
    foreach ($command in $commands) {
        # Dot-sourcing (`. "$PSScriptRoot\_common.ps1"`) is a PowerShell
        # operation, not a native call.
        if ($command.InvocationOperator -eq 'Dot') { continue }

        $name = $command.GetCommandName()
        # `& $venvPy ...` has no static name; that is the exact shape banned.
        if ($null -eq $name) {
            $offenders += "line $($command.Extent.StartLineNumber): $($command.Extent.Text)"
            continue
        }
        if ($name -match '\.exe$' -or $name -in @('python', 'pip', 'npm', 'pnpm', 'node', 'alembic', 'uvicorn', 'git')) {
            $offenders += "line $($command.Extent.StartLineNumber): $($command.Extent.Text)"
        }
    }

    if ($offenders.Count -gt 0) {
        Write-Host "  FAIL  $($file.Name) calls native commands directly" -ForegroundColor Red
        Write-Host '          Route them through Invoke-Checked / Test-NativeExitCode / Get-NativeOutput.' -ForegroundColor Yellow
        $offenders | ForEach-Object { Write-Host "          $_" -ForegroundColor Red }
        $script:Failures++
    } else {
        Write-Host "  pass  $($file.Name)" -ForegroundColor Green
    }
}

Write-Host ''
if ($script:Failures -gt 0) {
    Write-Host "$script:Failures script(s) failed static checks." -ForegroundColor Red
    exit 1
}
Write-Host 'All scripts passed static checks.' -ForegroundColor Green
exit 0
