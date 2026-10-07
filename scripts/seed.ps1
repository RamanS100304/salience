#Requires -Version 5.1
<#
    Salience — load the demo dataset.

    Creates one account per role. Idempotent: existing accounts are left alone,
    so re-running never overwrites a password you have changed. The script
    refuses to run when ENVIRONMENT=production.

    -Demo also writes the demo dataset (M6): three subjects and twelve
    conversations over twelve weeks, owned by the seeded Researcher, with every
    subject turn analysed by the configured provider. Also idempotent. On Neon
    it takes a minute or two, because each analysis is a round trip.

    Usage:  .\scripts\seed.ps1
            .\scripts\seed.ps1 -Demo
#>
param(
    [switch]$Demo
)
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
    $seedArgs = @('-m', 'app.db.seed')
    if ($Demo) { $seedArgs += '--demo' }
    Invoke-Checked -Description 'Seeding' -Command (Get-VenvPython) -Arguments $seedArgs
    Write-Host 'Demo dataset loaded.' -ForegroundColor Green
} finally { Pop-Location }
