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
fc /b requirements.txt .venv\requirements.installed >nul 2>nul || (
  echo [2/4] Installing backend packages ^(first run, or after an update^)...
  .venv\Scripts\python -m pip install -r requirements.txt && copy /y requirements.txt .venv\requirements.installed >nul
)
if not exist .env copy .env.example .env >nul
start "Lumen backend" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --reload --port 8765"

cd ..\frontend
fc /b package.json node_modules\.package.installed >nul 2>nul || (
  echo [3/4] Installing frontend packages ^(first run, or after an update^)...
  call npm install && copy /y package.json node_modules\.package.installed >nul
)
start "Lumen frontend" cmd /k "npm run dev"

where ollama >nul 2>nul && (curl -s http://localhost:11434/api/tags >nul 2>nul || start "" /min ollama serve)
echo [4/4] Opening Lumen in your browser...
timeout /t 6 >nul
start http://localhost:5173
