@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================================
echo IntraSocial - LAN Internal Social Media Platform
echo ============================================================

set "UV_BIN=uv"
where uv >nul 2>&1
if errorlevel 1 (
    if exist "%USERPROFILE%\.local\bin\uv.exe" (
        set "UV_BIN=%USERPROFILE%\.local\bin\uv.exe"
    ) else (
        echo [ERROR] uv was not found in PATH or %USERPROFILE%\.local\bin\uv.exe
        exit /b 1
    )
)

echo [1/3] Checking environment and dependencies...
if not exist ".venv\Scripts\streamlit.exe" (
    "%UV_BIN%" sync
    if errorlevel 1 (
        echo [ERROR] Dependency sync failed.
        exit /b 1
    )
)

for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4 Address"') do (
    set "RAW_IP=%%a"
    set "LAN_IP=!RAW_IP: =!"
    goto :ip_found
)
set "LAN_IP=localhost"
:ip_found

echo [2/3] Starting FastAPI REST API on http://0.0.0.0:8000 ...
start "IntraSocial API (8000)" cmd /k ""%UV_BIN%" run uvicorn intrasocial.api.main:app --host 0.0.0.0 --port 8000"

timeout /t 2 /nobreak >nul

echo [3/3] Starting Streamlit Web UI on http://0.0.0.0:8501 ...
echo.
echo Local UI:       http://localhost:8501
echo LAN / Mobile:   http://%LAN_IP%:8501
echo REST API Docs:  http://localhost:8000/docs
echo.
start "IntraSocial UI (8501)" cmd /k ""%UV_BIN%" run streamlit run intrasocial/ui/app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true"

endlocal
