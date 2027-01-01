# Provision Langfuse dashboards. Does not print secrets.
# Usage: .\scripts\dashboards.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not $env:APP_ENV) {
    $env:APP_ENV = "local"
}
if (-not $env:LANGFUSE_BASE_URL -and -not $env:LANGFUSE_HOST) {
    $env:LANGFUSE_BASE_URL = "http://localhost:3000"
}

$python = "python"
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path -LiteralPath $venvPython) {
    $python = $venvPython
}

$passEnv = Join-Path $Root ".env.pass"
$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
if (Test-Path -LiteralPath $passEnv) {
    & (Join-Path $PSScriptRoot "with-secrets.ps1") $python -m app.dashboards
    $code = $LASTEXITCODE
} else {
    & $python -m app.dashboards
    $code = $LASTEXITCODE
}
$ErrorActionPreference = $prev
if ($null -eq $code) {
    $code = 1
}
exit $code
