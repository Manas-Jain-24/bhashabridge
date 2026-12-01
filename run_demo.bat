@echo off
setlocal enabledelayedexpansion
title BhashaBridge Live Demo Launcher

echo ===================================================
echo     BhashaBridge Full-Stack Demo Launcher
echo   Indic Language Learning & Script Bridge Platform
echo ===================================================
echo.

cd /d "%~dp0"

REM --- 1. Find Python ---
set PYTHON_EXE=
if exist ".\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=.\.venv\Scripts\python.exe"
) else if exist ".\backend\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=.\backend\.venv\Scripts\python.exe"
) else (
    where python.exe >nul 2>&1
    if !errorlevel! equ 0 set "PYTHON_EXE=python.exe"
)

if "%PYTHON_EXE%"=="" (
    echo [ERROR] Python environment not found!
    pause
    exit /b 1
)

REM --- 2. Find Node / Vite ---
set NODE_EXE=
if exist "%APPDATA%\Antigravity\bin\agy-node.cmd" (
    set "NODE_EXE=%APPDATA%\Antigravity\bin\agy-node.cmd"
) else if exist "%ProgramFiles%\nodejs\node.exe" (
    set "NODE_EXE=%ProgramFiles%\nodejs\node.exe"
) else (
    where node.exe >nul 2>&1
    if !errorlevel! equ 0 set "NODE_EXE=node.exe"
)

echo [*] Starting Backend Server on http://127.0.0.1:8000 ...
start "BhashaBridge Backend API (Port 8000)" cmd /k "cd /d %~dp0backend & "%PYTHON_EXE%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"

echo [*] Starting Frontend Server on http://localhost:5173 ...
if exist "frontend\node_modules\vite\bin\vite.js" if not "%NODE_EXE%"=="" (
    start "BhashaBridge Frontend (Port 5173)" cmd /k "cd /d %~dp0frontend & call "%NODE_EXE%" node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173"
) else (
    start "BhashaBridge Frontend (Port 5173)" cmd /k "cd /d %~dp0frontend & npm run dev"
)

echo.
echo ===================================================
echo   Servers are launching!
echo.
echo   [1] Frontend App Demo:   http://localhost:5173
echo   [2] Backend API Docs:    http://127.0.0.1:8000/docs
echo   [3] Backend Health API:  http://127.0.0.1:8000/api/health
echo ===================================================
echo.
echo Opening demo in default browser in 3 seconds...
timeout /t 3 >nul
start http://localhost:5173

pause
