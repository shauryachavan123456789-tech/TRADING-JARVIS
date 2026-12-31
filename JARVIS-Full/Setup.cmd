@echo off
setlocal
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "jarvis\.venv\Scripts\python.exe" goto packages
if exist "%PY%" (
  "%PY%" -m venv jarvis\.venv
) else (
  py -3.12 -m venv jarvis\.venv
)
if errorlevel 1 goto python
:packages
set "V=jarvis\.venv\Scripts\python.exe"
"%V%" -m pip install -r jarvis\requirements.txt
if errorlevel 1 (
  echo Exact packages unavailable. Trying compatible packages.
  "%V%" -m pip install -r jarvis\requirements-loose.txt
  if errorlevel 1 goto fail
)
"%V%" -m pip check
if errorlevel 1 goto fail
"%V%" -B -c "import sys;sys.path.insert(0,'jarvis/server');import main,config;assert config.TOKEN"
if errorlevel 1 goto fail
echo Setup complete. Use Start JARVIS.cmd for future launches.
choice /M "Launch JARVIS now"
if errorlevel 2 exit /b 0
call "Start JARVIS.cmd"
exit /b
:python
echo Install Python 3.12 x64 with its launcher from python.org and retry.
goto stop
:fail
echo Setup did not finish. Check the error above and your internet connection.
:stop
pause
exit /b 1
