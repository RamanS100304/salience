#Requires -Version 5.1
<#
    Salience — one-time developer bootstrap (Windows / PowerShell).

    Creates the backend virtual environment, installs Python and Node
    dependencies, and copies the .env templates if they do not exist yet.

    Usage:  pwsh -File scripts/bootstrap.ps1     (or)     .\scripts\bootstrap.ps1

    Every native command goes through the helpers in _common.ps1. Read the
    comment at the top of that file before replacing any of them with a bare
    call — pip and npm both write to stderr on a successful run, which under
    Windows PowerShell 5.1 is enough to abort this script.
#>
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$Root = Get-RepoRoot
Set-Location $Root

# --------------------------------------------------------- prerequisites ----
Write-Step 'Checking prerequisites'

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Stop-WithHint 'python was not found on PATH.' 'Install Python 3.12 (tick "Add python.exe to PATH") and re-run.'
}
$pyVersion = Get-NativeOutput -Command 'python' -Arguments @('-c', "import sys; print('.'.join(map(str, sys.version_info[:2])))")
if ($pyVersion -notin @('3.12', '3.13')) {
    Write-Warn "Python '$pyVersion' detected; the project is supported on 3.12 and 3.13."
} else {
    Write-Ok "Python $pyVersion"
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Stop-WithHint 'node was not found on PATH.' 'Install Node.js 20 or newer and re-run.'
}
Write-Ok "Node $(Get-NativeOutput -Command 'node' -Arguments @('--version'))"

if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
    Write-Warn 'pnpm not found - installing it globally via npm.'
    Invoke-Checked -Description 'Installing pnpm' -Command 'npm' -Arguments @('install', '-g', 'pnpm')
}
Write-Ok "pnpm $(Get-NativeOutput -Command 'pnpm' -Arguments @('--version'))"

# ------------------------------------------------------------- virtualenv ----
Write-Step 'Creating the backend virtual environment (apps\api\.venv)'
$venvPy = Get-VenvPython
if (-not (Test-Path $venvPy)) {
    Invoke-Checked -Description 'Creating the virtual environment' `
        -Command 'python' -Arguments @('-m', 'venv', 'apps\api\.venv')
}
if (-not (Test-Path $venvPy)) {
    Stop-WithHint 'The virtual environment was created but python.exe is not where it should be.' `
        "Expected: $venvPy"
}
Invoke-Checked -Description 'Upgrading pip' `
    -Command $venvPy -Arguments @('-m', 'pip', 'install', '--upgrade', 'pip', '--quiet') -Quiet
Write-Ok 'virtualenv ready'

# ----------------------------------------------------------- dependencies ----
Write-Step 'Installing backend dependencies'
Push-Location (Join-Path $Root 'apps\api')
try {
    Invoke-Checked -Description 'Installing backend dependencies' `
        -Command $venvPy -Arguments @('-m', 'pip', 'install', '-e', '.[dev]')
} finally { Pop-Location }
Write-Ok 'backend dependencies installed'

Write-Step 'Installing Chromium for PDF reports (M7)'
Invoke-Checked -Description 'Installing Chromium' `
    -Command $venvPy -Arguments @('-m', 'playwright', 'install', 'chromium')

Write-Step 'Installing frontend dependencies'
Invoke-Checked -Description 'Installing frontend dependencies' -Command 'pnpm' -Arguments @('install')
Write-Ok 'frontend dependencies installed'

# ------------------------------------------------------- environment files ----
Write-Step 'Preparing environment files'
if (-not (Test-Path 'apps\api\.env')) {
    Copy-Item 'apps\api\.env.example' 'apps\api\.env'
    Write-Warn 'Created apps\api\.env - you MUST fill in DATABASE_URL and DIRECT_DATABASE_URL.'
} else { Write-Ok 'apps\api\.env already exists' }

if (-not (Test-Path 'apps\web\.env.local')) {
    Copy-Item 'apps\web\.env.example' 'apps\web\.env.local'
    Write-Ok 'Created apps\web\.env.local'
} else { Write-Ok 'apps\web\.env.local already exists' }

# ------------------------------------------------------------ jwt secret ----
Write-Step 'Generating a JWT secret you can paste into apps\api\.env'
$secret = Get-NativeOutput -Command $venvPy -Arguments @('-c', 'import secrets; print(secrets.token_urlsafe(48))')
if ($secret) {
    Write-Host "   JWT_SECRET_KEY=$secret" -ForegroundColor Magenta
} else {
    Write-Warn 'Could not generate a secret; set JWT_SECRET_KEY yourself.'
}

Write-Host "`nBootstrap complete." -ForegroundColor Green
Write-Host 'Next: put your Neon connection strings in apps\api\.env, then run:' -ForegroundColor Green
Write-Host '  .\scripts\migrate.ps1' -ForegroundColor White
Write-Host '  .\scripts\seed.ps1' -ForegroundColor White
Write-Host '  .\scripts\dev.ps1' -ForegroundColor White
