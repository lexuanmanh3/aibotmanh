@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Missing reviewed Python environment. Follow README.md first.
  pause
  exit /b 1
)
start "AIBotManh local test" ".venv\Scripts\pythonw.exe" "scripts\start_local.py"
