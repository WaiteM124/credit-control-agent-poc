# Load Langfuse keys from a Proton Pass Login item into the process environment.
# Does not print secret values.
#
# Dot-source to keep the keys in the current session:
#   . .\scripts\load-langfuse-keys.ps1
#   . .\scripts\load-langfuse-keys.ps1 -Item langfuse-poc-starter
#   . .\scripts\load-langfuse-keys.ps1 -HostUrl http://localhost:3000
#
# Or run a command with the keys in the child process:
#   .\scripts\load-langfuse-keys.ps1 -Run python -m app.preflight

param(
    [string]$Vault = "Personal",
    [string]$Item = "",
    [string]$HostUrl = "",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Run
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Find-PassCli {
    $fromPath = Get-Command pass-cli -ErrorAction SilentlyContinue
    if ($null -ne $fromPath) {
        return $fromPath.Source
    }
    $default = "C:\Users\Miles\AppData\Local\Programs\ProtonPass\pass-cli.exe"
    if (Test-Path -LiteralPath $default) {
        return $default
    }
    return $null
}

function Get-DomainProjectName {
    $domainFile = Join-Path $Root "config\domain.yaml"
    foreach ($line in Get-Content -LiteralPath $domainFile) {
        if ($line -match '^\s*langfuse_project_name:\s*(.+)\s*$') {
            return $Matches[1].Trim().Trim('"').Trim("'")
        }
    }
    throw "config/domain.yaml is missing langfuse_project_name"
}

$passCli = Find-PassCli
if ($null -eq $passCli) {
    Write-Error "pass-cli was not found on PATH or at C:\Users\Miles\AppData\Local\Programs\ProtonPass\pass-cli.exe. Install Proton Pass CLI, then run pass-cli login."
    exit 2
}

$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $passCli info *> $null
$infoCode = $LASTEXITCODE
$ErrorActionPreference = $prev
if ($infoCode -ne 0) {
    Write-Error "pass-cli is installed but not logged in, or the session is invalid. Run pass-cli login, then pass-cli info to confirm the session."
    exit 2
}

if (-not $Item) {
    $Item = Get-DomainProjectName
}

$publicRef = "pass://$Vault/$Item/username"
$secretRef = "pass://$Vault/$Item/password"

$ErrorActionPreference = "Continue"
$publicKey = & $passCli item view $publicRef
$publicCode = $LASTEXITCODE
$secretKey = & $passCli item view $secretRef
$secretCode = $LASTEXITCODE
$ErrorActionPreference = "Stop"

if ($publicCode -ne 0 -or $secretCode -ne 0) {
    Write-Error "pass-cli could not read the Login item $Item in vault $Vault. Store the public key in username and the secret key in password."
    exit 2
}

$publicText = (($publicKey | Out-String).Trim())
$secretText = (($secretKey | Out-String).Trim())
if (-not $publicText -or -not $secretText) {
    Write-Error "Proton Pass returned an empty Langfuse key for item $Item."
    exit 2
}

$env:LANGFUSE_PUBLIC_KEY = $publicText
$env:LANGFUSE_SECRET_KEY = $secretText

if ($HostUrl) {
    $env:LANGFUSE_HOST = $HostUrl
    $env:LANGFUSE_BASE_URL = $HostUrl
} elseif (-not $env:LANGFUSE_HOST -and -not $env:LANGFUSE_BASE_URL) {
    $env:LANGFUSE_HOST = "http://localhost:3000"
    $env:LANGFUSE_BASE_URL = "http://localhost:3000"
} elseif (-not $env:LANGFUSE_HOST) {
    $env:LANGFUSE_HOST = $env:LANGFUSE_BASE_URL
} elseif (-not $env:LANGFUSE_BASE_URL) {
    $env:LANGFUSE_BASE_URL = $env:LANGFUSE_HOST
}

if ($Run -and $Run.Count -gt 0) {
    $runPrev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $Run[0] @($Run | Select-Object -Skip 1)
    $code = $LASTEXITCODE
    $ErrorActionPreference = $runPrev
    if ($null -eq $code) {
        $code = 1
    }
    exit $code
}

Write-Host "Loaded Langfuse keys from Login item $Item into the process environment."
