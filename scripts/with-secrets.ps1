# Run a command with Proton Pass secrets when .env.pass exists.
# Usage: .\scripts\with-secrets.ps1 python -m app

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if ($args.Count -eq 0) {
    Write-Error "usage: .\scripts\with-secrets.ps1 <command> [args...]"
    exit 2
}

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

$passEnv = Join-Path $Root ".env.pass"
if (Test-Path -LiteralPath $passEnv) {
    $passCli = Find-PassCli
    if ($null -eq $passCli) {
        Write-Error "pass-cli was not found on PATH or at C:\Users\Miles\AppData\Local\Programs\ProtonPass\pass-cli.exe. Install Proton Pass CLI, then run pass-cli login."
        exit 2
    }
    & $passCli info *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Error "pass-cli is installed but not logged in, or the session is invalid. Run pass-cli login, then pass-cli info to confirm the session."
        exit 2
    }
}

$python = "python"
$venvScripts = Join-Path $Root ".venv\Scripts"
$venvPython = Join-Path $venvScripts "python.exe"
if (Test-Path -LiteralPath $venvPython) {
    $python = $venvPython
    $env:PATH = "$venvScripts;$env:PATH"
}

$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $python -m app.with_secrets -- @args
$code = $LASTEXITCODE
$ErrorActionPreference = $prev
if ($null -eq $code) {
    $code = 1
}
exit $code
