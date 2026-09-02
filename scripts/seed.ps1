#Requires -Version 5.1
<#
    PulseAI — load the demo dataset.

    The seed data arrives with Module 3, which is the first module to define a
    conversation hierarchy worth seeding. Until then this reports that plainly
    rather than failing with an import error; from M3 onward it just works, with
    no change to this file.

    Usage:  .\scripts\seed.ps1
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot

if (-not (Test-Path (Join-Path $Root 'apps\api\app\db\seed.py'))) {
    Write-Host 'Nothing to seed yet.' -ForegroundColor Yellow
    Write-Host 'The demo dataset ships with Module 3 (Conversation Manager).'
    exit 0
}

Push-Location (Join-Path $Root 'apps\api')
try {
    & .\.venv\Scripts\python.exe -m app.db.seed
    Write-Host 'Demo dataset loaded.' -ForegroundColor Green
} finally { Pop-Location }
