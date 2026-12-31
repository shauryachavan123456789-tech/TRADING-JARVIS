@echo off
rem Read-only gold forward test. Open MetaTrader 5 first. Close this window or press Ctrl+C to stop.
cd /d "%~dp0.."
set "PY=python"
if exist "jarvis\.venv\Scripts\python.exe" set "PY=jarvis\.venv\Scripts\python.exe"
"%PY%" -u lab\scripts\forward_test.py
pause
