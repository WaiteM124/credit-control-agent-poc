# Provider-agnostic eval. Does not print secrets.
# Usage:
#   .\scripts\eval-model.ps1
#   .\scripts\eval-model.ps1 -Provider local -Split dev -Limit 30

param(
    [ValidateSet("offline", "openai", "azure_openai", "local")]
    [string]$Provider = "",
    [ValidateSet("holdout", "dev")]
    [string]$Split = "holdout",
    [int]$Limit = 0,
    [int]$Seed = 0,
    [string]$Model = "",
    [switch]$NoResume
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

$evalArgs = @("evals/run_model.py", "--split", $Split, "--seed", "$Seed")
if ($Provider) {
    $evalArgs += @("--provider", $Provider)
}
if ($Limit -gt 0) {
    $evalArgs += @("--limit", "$Limit")
}
if ($Model) {
    $evalArgs += @("--model", $Model)
}
if ($NoResume) {
    $evalArgs += "--no-resume"
}

$env:PYTHONPATH = "."
$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $python @evalArgs
$code = $LASTEXITCODE
$ErrorActionPreference = $prev
if ($null -eq $code) {
    $code = 1
}
exit $code
