#Requires -Version 5.1
<#  Applies all pending Alembic migrations to the branch in DIRECT_DATABASE_URL. #>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Push-Location (Join-Path $Root 'apps/api')
try {
    & .\.venv\Scripts\alembic.exe upgrade head
    Write-Host 'Migrations applied.' -ForegroundColor Green
} finally { Pop-Location }
