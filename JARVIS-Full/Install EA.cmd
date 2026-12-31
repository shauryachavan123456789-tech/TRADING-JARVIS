@echo off
cd /d "%~dp0"
set "DEST=%APPDATA%\MetaQuotes\Terminal"
echo Available MT5 data folders:
for /d %%D in ("%DEST%\*") do if exist "%%D\MQL5\Experts" echo %%~nxD
echo In MT5 use File - Open Data Folder. Copy the 32-character folder name.
set "MT5ID="
set /p "MT5ID=Paste the folder name here: "
powershell.exe -NoProfile -Command "if ($env:MT5ID -cnotmatch '^[a-fA-F0-9]{32}$') {exit 1}; $d=Join-Path $env:DEST ($env:MT5ID+'\MQL5\Experts'); if (!(Test-Path $d) -or (Test-Path (Join-Path $d 'JarvisPublic'))) {exit 1}; Copy-Item -LiteralPath '.\Experts\JarvisPublic' -Destination $d -Recurse -ErrorAction Stop"
if errorlevel 1 (
  echo Invalid destination or JarvisPublic already exists. See EA_GUIDE.md.
  pause
  exit /b 1
)
echo Copied. Open JarvisStock.mq5 in MetaEditor and press F7.
pause
