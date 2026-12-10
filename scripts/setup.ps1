# One-time Windows setup: Python virtual environment, backend, frontend, .env.
# Run from the repository root:
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

function Require($name, $hint) {
    if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
        throw "$name was not found. $hint"
    }
}
Require python 'Install Python 3.11 or newer and tick "Add python.exe to PATH".'
Require node 'Install Node.js 22.12 or newer.'
Require npm 'npm comes with Node.js.'

# npm and git fail on very deep folders because of the Windows path limit.
$root = (Get-Location).Path
if ($root.Length -gt 120) {
    Write-Warning "This folder path is $($root.Length) characters long. If npm install fails, move the project to a short path such as C:\dev\BriefReady."
}

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host 'Created .env from .env.example.'
}

if (-not (Test-Path .venv\Scripts\python.exe)) {
    python -m venv .venv
}
& .venv\Scripts\python.exe -m pip install --quiet --upgrade pip
& .venv\Scripts\python.exe -m pip install --quiet -e './backend[dev]'
if ($LASTEXITCODE -ne 0) { throw 'Backend install failed.' }

Push-Location frontend
try {
    npm ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) {
        throw 'Frontend install failed. If the app is running, stop it (Ctrl+C) and run setup again.'
    }
} finally {
    Pop-Location
}

Write-Host ''
Write-Host 'Setup complete. Start the app with:'
Write-Host '  powershell -ExecutionPolicy Bypass -File scripts\dev.ps1'
