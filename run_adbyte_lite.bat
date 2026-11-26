@echo off
setlocal
cd /d "%~dp0"
if exist ADByteLite.exe (
  start "" "%~dp0ADByteLite.exe"
) else (
  py -3 main.py
  if errorlevel 1 pause
)
