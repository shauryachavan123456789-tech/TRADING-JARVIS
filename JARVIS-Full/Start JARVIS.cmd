@echo off
cd /d "%~dp0"
if not exist "jarvis\.venv\Scripts\python.exe" (
  echo Run Setup.cmd first.
  pause
  exit /b 1
)
call jarvis\start_jarvis.bat
