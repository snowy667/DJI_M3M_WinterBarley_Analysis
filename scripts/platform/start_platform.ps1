param([int]$Port = 8501)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$ProjectPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $ProjectPython)) {
    throw 'Project Python not found. Create .venv and install requirements-platform.txt first.'
}
Push-Location -LiteralPath $ProjectRoot
try {
    & $ProjectPython -m streamlit run app/streamlit_app.py --server.address 127.0.0.1 --server.port $Port --server.headless false
} finally {
    Pop-Location
}
