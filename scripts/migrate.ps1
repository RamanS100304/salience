#Requires -Version 5.1
<#
    Applies all pending Alembic migrations to the branch in DIRECT_DATABASE_URL.

    Usage:  .\scripts\migrate.ps1
#>
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

Assert-Venv
Assert-EnvFile
Assert-BackendDependencies

Push-Location (Join-Path (Get-RepoRoot) 'apps\api')
try {
    Invoke-Checked -Description 'Migration' `
        -Command (Join-Path (Get-RepoRoot) 'apps\api\.venv\Scripts\alembic.exe') `
        -Arguments @('upgrade', 'head')
    Write-Host "`nMigrations applied." -ForegroundColor Green
} finally { Pop-Location }
