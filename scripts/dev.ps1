# Start the backend (port 8004) and frontend (port 3000) on Windows.
# Run from the repository root:
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
# Press Ctrl+C to stop both.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Test-Path .venv\Scripts\uvicorn.exe)) {
    throw 'Run scripts\setup.ps1 first.'
}
foreach ($port in 8004, 3000) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $port is already in use. Stop the other server first."
    }
}

$backend = Start-Process -FilePath .venv\Scripts\uvicorn.exe -NoNewWindow -PassThru -ArgumentList @(
    'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1',
    '--port', '8004', '--no-access-log'
)
try {
    Write-Host 'Backend: http://127.0.0.1:8004  Frontend: http://localhost:3000'
    Push-Location frontend
    node node_modules/vite/bin/vite.js --host localhost --port 3000 --strictPort
} finally {
    Pop-Location
    if (-not $backend.HasExited) {
        Stop-Process -Id $backend.Id -Force
    }
}
