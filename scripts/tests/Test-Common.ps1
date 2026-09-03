#Requires -Version 5.1
<#
    Regression tests for scripts\_common.ps1.

    These exist because three separate releases of the Salience dev scripts were
    shipped broken in the same way: a native command wrote to stderr, and under
    Windows PowerShell 5.1 with $ErrorActionPreference = 'Stop' that alone
    aborted the script - even when the command had succeeded. Type checking and
    code review both missed it. Only running the code catches it.

    Runs on Windows PowerShell 5.1, PowerShell 7 on Windows, and PowerShell 7 on
    Linux (which is where CI runs them). Exits non-zero on any failure.

    Usage:  .\scripts\tests\Test-Common.ps1
#>
param(
    # Internal. Re-invoked in a child process to observe a failure that calls
    # exit, without taking the test run down with it. Passing the command
    # through a parameter rather than an interpolated script string keeps the
    # shell quoting out of the test.
    [switch] $ChildFailureProbe
)
$ErrorActionPreference = 'Stop'   # deliberately the hostile setting
. (Join-Path (Split-Path -Parent $PSScriptRoot) '_common.ps1')

$script:Failures = 0

function Assert-Equal([string]$Name, $Expected, $Actual) {
    if ($Expected -eq $Actual) {
        Write-Host "  pass  $Name" -ForegroundColor Green
    } else {
        Write-Host "  FAIL  $Name" -ForegroundColor Red
        Write-Host "          expected: '$Expected'" -ForegroundColor Red
        Write-Host "          actual:   '$Actual'" -ForegroundColor Red
        $script:Failures++
    }
}

# $IsWindows does not exist on 5.1, which only ever runs on Windows.
$onWindows = if ($null -eq $IsWindows) { $true } else { $IsWindows }

<#
    Build a native command that writes the given text to stdout and stderr and
    exits with the given code, using whichever shell the host actually has.
#>
function New-FakeCommand {
    param([string]$StdOut = '', [string]$StdErr = '', [int]$ExitCode = 0)

    if ($onWindows) {
        $parts = @()
        if ($StdOut) { $parts += "echo $StdOut" }
        if ($StdErr) { $parts += "echo $StdErr 1>&2" }
        $parts += "exit /b $ExitCode"
        return @{ Command = 'cmd.exe'; Arguments = @('/c', ($parts -join '& ')) }
    }

    $parts = @()
    if ($StdOut) { $parts += "echo '$StdOut'" }
    if ($StdErr) { $parts += "echo '$StdErr' >&2" }
    $parts += "exit $ExitCode"
    return @{ Command = '/bin/sh'; Arguments = @('-c', ($parts -join '; ')) }
}

if ($ChildFailureProbe) {
    $fake = New-FakeCommand -StdErr 'nope' -ExitCode 9
    Invoke-Checked -Description 'deliberate failure' -Command $fake.Command -Arguments $fake.Arguments -Quiet
    Write-Host 'SCRIPT-CONTINUED'   # must never be reached
    exit 0
}

function Invoke-Fake {
    param([hashtable]$Fake, [string]$Via)
    switch ($Via) {
        'native' { return Invoke-Native      -Command $Fake.Command -Arguments $Fake.Arguments -Quiet }
        'probe'  { return Test-NativeExitCode -Command $Fake.Command -Arguments $Fake.Arguments }
        'output' { return Get-NativeOutput   -Command $Fake.Command -Arguments $Fake.Arguments }
    }
}

Write-Host "`nInvoke-Native" -ForegroundColor Cyan

# The regression that started all of this: alembic and pip log to stderr on a
# perfectly successful run. That must read as success, not as a fatal error.
Assert-Equal 'stderr on a successful run is not an error' 0 `
    (Invoke-Fake (New-FakeCommand -StdErr 'INFO Running upgrade' -ExitCode 0) 'native')

# And the import probe: designed to fail, its traceback goes to stderr, and the
# caller must get the exit code back rather than being killed by it.
Assert-Equal 'stderr on a failing run returns the exit code' 1 `
    (Invoke-Fake (New-FakeCommand -StdErr 'ModuleNotFoundError' -ExitCode 1) 'native')

Assert-Equal 'silent success' 0 (Invoke-Fake (New-FakeCommand) 'native')
Assert-Equal 'exit code is propagated verbatim' 42 (Invoke-Fake (New-FakeCommand -ExitCode 42) 'native')

# A command that cannot be launched must never inherit the previous exit code.
$missing = Invoke-Native -Command 'salience-no-such-command-exists' -Quiet
Assert-Equal 'a missing executable is non-zero' $true ($missing -ne 0)

Assert-Equal '$ErrorActionPreference is restored' 'Stop' $ErrorActionPreference

Write-Host "`nTest-NativeExitCode" -ForegroundColor Cyan
Assert-Equal 'failing probe' 1 (Invoke-Fake (New-FakeCommand -StdErr 'boom' -ExitCode 1) 'probe')
Assert-Equal 'passing probe' 0 (Invoke-Fake (New-FakeCommand -StdOut 'ok') 'probe')

Write-Host "`nGet-NativeOutput" -ForegroundColor Cyan
Assert-Equal 'stderr never contaminates the value' '3.12' `
    (Invoke-Fake (New-FakeCommand -StdOut '3.12' -StdErr 'WARNING: a new release of pip is available') 'output')
Assert-Equal 'output is trimmed' 'v20.11.0' (Invoke-Fake (New-FakeCommand -StdOut 'v20.11.0') 'output')
Assert-Equal 'no stdout yields empty string' '' (Invoke-Fake (New-FakeCommand -StdErr 'only stderr') 'output')
Assert-Equal 'missing executable yields empty string' '' (Get-NativeOutput -Command 'salience-no-such-command-exists')

Write-Host "`nInvoke-Checked" -ForegroundColor Cyan

# Must not stop the script when the command succeeded but chattered on stderr.
$chatty = New-FakeCommand -StdErr 'INFO context impl PostgresqlImpl' -ExitCode 0
Invoke-Checked -Description 'chatty success' -Command $chatty.Command -Arguments $chatty.Arguments -Quiet
Assert-Equal 'a chatty success does not stop the script' $true $true

# Must stop the script when the command genuinely failed. Invoke-Checked calls
# exit, so this runs in a child process.
$host_exe = (Get-Process -Id $PID).Path
$childOutput = Get-NativeOutput -Command $host_exe `
    -Arguments @('-NoLogo', '-NoProfile', '-File', $PSCommandPath, '-ChildFailureProbe')

Assert-Equal 'a genuine failure stops the script' $false ($childOutput -match 'SCRIPT-CONTINUED')
Assert-Equal 'the failure is reported with its exit code' $true ($childOutput -match 'exit code 9')

Write-Host ''
if ($script:Failures -gt 0) {
    Write-Host "$script:Failures test(s) failed." -ForegroundColor Red
    exit 1
}
Write-Host 'All _common.ps1 tests passed.' -ForegroundColor Green
exit 0
