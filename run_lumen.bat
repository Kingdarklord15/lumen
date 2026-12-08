@echo off
REM One-click launcher for Lumen (Windows). Double-click to start.
cd /d "%~dp0"

where python >nul 2>nul || (echo Python 3.10+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
where npm >nul 2>nul || (echo Node.js 18+ is required: https://nodejs.org/ & pause & exit /b 1)

cd backend
if not exist .venv (
  echo [1/4] Creating Python environment...
  python -m venv .venv
)
if not exist .venv\.installed (
  echo [2/4] Installing backend packages ^(first run only^)...
  .venv\Scripts\python -m pip install -r requirements.txt && type nul > .venv\.installed
)
if not exist .env copy .env.example .env >nul
start "Lumen backend" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --reload --port 8000"

cd ..\frontend
if not exist node_modules (
  echo [3/4] Installing frontend packages ^(first run only^)...
  call npm install
)
start "Lumen frontend" cmd /k "npm run dev"

echo [4/4] Opening Lumen in your browser...
timeout /t 6 >nul
start http://localhost:5173
