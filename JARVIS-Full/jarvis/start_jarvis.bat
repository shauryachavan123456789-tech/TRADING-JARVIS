@echo off
rem Starts JARVIS. Close this window to stop it.
cd /d "%~dp0"
".venv\Scripts\python.exe" server\main.py
pause
