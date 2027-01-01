# Paired comparison of two eval runs. Does not print secrets.
# Usage: .\scripts\compare.ps1 -RunA evals\reports\latest.json -RunB 2

param(
    [Parameter(Mandatory = $true)]
    [string]$RunA,
    [Parameter(Mandatory = $true)]
    [string]$RunB
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not $env:APP_ENV) {
    $env:APP_ENV = "local"
}

$python = "python"
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path -LiteralPath $venvPython) {
    $python = $venvPython
}

$env:PYTHONPATH = "."
$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $python evals/compare_runs.py --run-a $RunA --run-b $RunB
$code = $LASTEXITCODE
$ErrorActionPreference = $prev
if ($null -eq $code) {
    $code = 1
}
exit $code
