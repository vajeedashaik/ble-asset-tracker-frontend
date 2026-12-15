# Starts the backend (FastAPI, port 8000) and the dashboard (Streamlit, port 8501) in two new PowerShell windows.
# Run from the repository root after creating both virtual environments (see README.md):
#   powershell -ExecutionPolicy Bypass -File .\run_all.ps1
# Optional: -RestrictedRooms "R2" to enable zone-violation alerts in the demo.
param(
    [string]$RestrictedRooms = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendPy = Join-Path $root "backend\.venv\Scripts\python.exe"
$frontendPy = Join-Path $root ".venv\Scripts\python.exe"
foreach ($p in @($backendPy, $frontendPy)) {
    if (-not (Test-Path $p)) { throw "Missing virtual environment: $p (see README.md setup)" }
}

$backendCmd = "Set-Location '$root\backend'; `$env:RESTRICTED_ROOM_IDS='$RestrictedRooms'; & '$backendPy' -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
$frontendCmd = "Set-Location '$root'; `$env:DEMO_FIXTURES='false'; `$env:API_BASE_URL='http://127.0.0.1:8000'; & '$frontendPy' -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501"

Start-Process powershell -ArgumentList "-NoExit", "-Command", $backendCmd
Start-Sleep -Seconds 3
Start-Process powershell -ArgumentList "-NoExit", "-Command", $frontendCmd
Write-Host "Backend:   http://127.0.0.1:8000/docs"
Write-Host "Live tracker: http://127.0.0.1:8000/live"
Write-Host "Replay and Simulation Lab: http://127.0.0.1:8501"
