#Requires -Version 5.1
<#
    Salience — load the demo dataset.

    Creates one account per role. Idempotent: existing accounts are left alone,
    so re-running never overwrites a password you have changed. The script
    refuses to run when ENVIRONMENT=production.

    Usage:  .\scripts\seed.ps1
#>
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$Root = Get-RepoRoot

if (-not (Test-Path (Join-Path $Root 'apps\api\app\db\seed.py'))) {
    Write-Host 'Nothing to seed yet.' -ForegroundColor Yellow
    Write-Host 'The demo dataset ships with Module 1.'
    exit 0
}

Assert-Venv
Assert-EnvFile
Assert-BackendDependencies

Push-Location (Join-Path $Root 'apps\api')
try {
    Invoke-Checked -Description 'Seeding' -Command (Get-VenvPython) -Arguments @('-m', 'app.db.seed')
    Write-Host 'Demo dataset loaded.' -ForegroundColor Green
} finally { Pop-Location }
