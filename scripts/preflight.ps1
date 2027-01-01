# Read-only Langfuse, model, masking and dataset checks. Does not print secrets.
# Usage: .\scripts\preflight.ps1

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

$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $python -m app.preflight
$code = $LASTEXITCODE
$ErrorActionPreference = $prev
if ($null -eq $code) {
    $code = 1
}
exit $code
