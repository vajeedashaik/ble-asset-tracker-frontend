$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    py -3 -m venv (Join-Path $PSScriptRoot ".venv")
    if ($LASTEXITCODE) { throw "Install Python 3.11 or 3.12 with the Windows launcher." }
}
& $python -m pip install --no-cache-dir -r (Join-Path $PSScriptRoot "requirements.txt")
if ($LASTEXITCODE) { throw "Receiver setup failed." }
