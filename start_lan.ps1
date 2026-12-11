$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "============================================================"
Write-Host "IntraSocial - LAN Internal Social Media Platform"
Write-Host "============================================================"

$uvCmd = Get-Command uv -ErrorAction SilentlyContinue
if ($uvCmd) {
    $uvBin = $uvCmd.Source
} elseif (Test-Path "$env:USERPROFILE\.local\bin\uv.exe") {
    $uvBin = "$env:USERPROFILE\.local\bin\uv.exe"
} else {
    Write-Error "uv was not found. Install uv or run via Python venv."
}

Write-Host "[1/3] Checking environment and dependencies..."
if (-not (Test-Path "$PSScriptRoot\.venv\Scripts\streamlit.exe")) {
    & $uvBin sync
}

$lanIp = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
    Select-Object -First 1 -ExpandProperty IPAddress)
if (-not $lanIp) { $lanIp = "localhost" }

Write-Host "[2/3] Starting FastAPI REST API on http://0.0.0.0:8000 ..."
Start-Process -FilePath $uvBin -WorkingDirectory $PSScriptRoot -ArgumentList "run", "uvicorn", "intrasocial.api.main:app", "--host", "0.0.0.0", "--port", "8000"

Start-Sleep -Seconds 2

Write-Host "[3/3] Starting Streamlit Web UI on http://0.0.0.0:8501 ..."
Write-Host "Local UI:      http://localhost:8501"
Write-Host "LAN / Mobile:  http://${lanIp}:8501"
Write-Host "REST API Docs: http://localhost:8000/docs"
Start-Process -FilePath $uvBin -WorkingDirectory $PSScriptRoot -ArgumentList "run", "streamlit", "run", "intrasocial/ui/app.py", "--server.address", "0.0.0.0", "--server.port", "8501", "--server.headless", "true"
