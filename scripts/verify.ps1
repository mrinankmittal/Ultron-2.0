# Lint, format check, tests, and types in one command.
#   powershell -ExecutionPolicy Bypass -File .\scripts\verify.ps1

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = (Get-Command python -ErrorAction Stop).Source
}

& $Python -m ultron --verify @args
exit $LASTEXITCODE
