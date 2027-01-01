# Publish eval scores to Langfuse. Does not print secrets.
# Usage:
#   .\scripts\eval-publish.ps1
#   .\scripts\eval-publish.ps1 -FromReport evals\reports\model-holdout.json

param(
    [ValidateSet("holdout", "dev")]
    [string]$Split = "holdout",
    [int]$Limit = 0,
    [int]$Seed = 0,
    [string]$Model = "",
    [string]$FromReport = ""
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

$evalArgs = @("evals/publish_langfuse.py", "--split", $Split, "--seed", "$Seed")
if ($Limit -gt 0) {
    $evalArgs += @("--limit", "$Limit")
}
if ($Model) {
    $evalArgs += @("--model", $Model)
}
if ($FromReport) {
    $evalArgs += @("--from-report", $FromReport)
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
