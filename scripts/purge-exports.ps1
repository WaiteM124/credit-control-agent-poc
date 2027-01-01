# Delete annotation and eval exports older than N days. Does not print secrets.
# Usage: .\scripts\purge-exports.ps1
#        .\scripts\purge-exports.ps1 -Days 30

param(
    [int]$Days = 0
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

$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
if ($Days -gt 0) {
    & $python -m app.purge_exports --days $Days
} else {
    & $python -m app.purge_exports
}
$code = $LASTEXITCODE
$ErrorActionPreference = $prev
if ($null -eq $code) {
    $code = 1
}
exit $code
