@echo off
setlocal
title Mustafa Enterprises - Expo AI Launcher

:: %~dp0 always resolves to the exact folder where this .bat file sits
set "ROOT=%~dp0"
set "BACKEND_DIR=%ROOT%Talking_AI_Agent"
set "FRONTEND_DIR=%ROOT%Talking_Ai_Agent_Frontend"
set "VENV_DIR=%ROOT%venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"

echo ==================================================
echo   Mustafa Enterprises - Expo AI Kiosk Launcher
echo   Location: %ROOT%
echo ==================================================

:: 1. Verify Python venv works at the current path (rebuild if moved to a new PC/folder)
set "NEED_VENV=0"
if not exist "%VENV_PY%" (
    set "NEED_VENV=1"
) else (
    "%VENV_PY%" -c "import google.genai, pydantic, numpy, sounddevice, websockets" >nul 2>&1
    if errorlevel 1 (
        echo [SETUP] Existing venv path invalid or missing packages. Rebuilding...
        rmdir /s /q "%VENV_DIR%"
        set "NEED_VENV=1"
    )
)

if "%NEED_VENV%"=="1" (
    echo [SETUP] Creating portable Python virtual environment...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Python is not installed or not in PATH on this PC.
        pause
        exit /b 1
    )
    "%VENV_PY%" -m pip install --upgrade pip
    "%VENV_PY%" -m pip install -r "%BACKEND_DIR%\requirements.txt"
)

:: 2. Install Frontend node_modules if missing on a new PC
if not exist "%FRONTEND_DIR%\node_modules" (
    echo [SETUP] Installing Frontend packages...
    pushd "%FRONTEND_DIR%"
    call npm install --legacy-peer-deps
    popd
)

:: 3. Start Backend & Frontend in their own directories
echo [START] Launching Voice Agent Backend...
start "Expo AI - Backend" /D "%BACKEND_DIR%" cmd /k ""%VENV_PY%" pythonvoiceAgent.py"

echo [START] Launching 3D Kiosk Frontend...
start "Expo AI - Frontend" /D "%FRONTEND_DIR%" cmd /k "npm run dev"

:: 4. Wait 4 seconds for Vite to finish starting and scanning dependencies, then open browser
echo [WAIT] Waiting 4 seconds for frontend to initialize...
timeout /t 4 /nobreak >nul
start "" "http://localhost:5173/"

endlocal