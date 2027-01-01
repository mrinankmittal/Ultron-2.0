# Reproducible install for a fresh clone. Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
# Prerequisites: Windows 11, Python 3.11 from python.org (py -3.11).
# Do not use a uv-managed interpreter for .venv: that python.exe is unsigned
# and Windows Application Control blocks it.

[CmdletBinding()]
param(
    [string]$Python = "3.11",
    [switch]$SkipPlaywright,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

function Write-Step([string]$Message) {
    Write-Host "==> $Message"
}

function Assert-Python311 {
    $probe = & py "-$Python" -c "import sys; print('%s.%s' % sys.version_info[:2])"
    if ($LASTEXITCODE -ne 0) {
        throw "Python $Python is not available. Install 3.11 and the py launcher."
    }
    if ($probe.Trim() -ne "3.11") {
        throw "ULTRON needs Python 3.11 (found $probe)."
    }
}

Write-Step "project $Root"
if ($DryRun) {
    Write-Host "python  $Python"
    Write-Host "venv    .venv"
    Write-Host "extras  voice,tools,llm,rag,vision,media,graph,dev"
    if (-not $SkipPlaywright) { Write-Host "browser Playwright Chromium" }
    Write-Host "dry run only; nothing was installed"
    exit 0
}

Assert-Python311

$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
Write-Step "py -$Python -m venv --copies .venv"
& py "-$Python" -m venv --copies .venv
if ($LASTEXITCODE -ne 0) { throw "venv create failed" }
Write-Step "pip install -e .[voice,tools,llm,rag,vision,media,graph,dev]"
& $VenvPython -m pip install -e ".[voice,tools,llm,rag,vision,media,graph,dev]"
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

if (-not $SkipPlaywright) {
    $Playwright = Join-Path $Root ".venv\Scripts\playwright.exe"
    Write-Step "playwright install chromium"
    & $Playwright install chromium
    if ($LASTEXITCODE -ne 0) { throw "playwright install chromium failed" }
}

if (-not (Test-Path (Join-Path $Root "config.toml"))) {
    Write-Host "Optional: Copy-Item config.example.toml config.toml"
}
Write-Host "Next: .\.venv\Scripts\python.exe -m ultron --check"
Write-Host "Then: .\.venv\Scripts\python.exe -m ultron"
