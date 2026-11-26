@echo off
setlocal
cd /d "%~dp0"

py -3 -m pip install --upgrade pip
if errorlevel 1 goto :failed
py -3 -m pip install -r requirements.txt -r requirements-build.txt
if errorlevel 1 goto :failed

py -3 -m PyInstaller --noconfirm --clean --onefile --windowed --name ADByteLite --collect-all customtkinter --collect-all darkdetect --add-data "VERSION;." main.py
if errorlevel 1 goto :failed

echo.
echo Build complete: dist\ADByteLite.exe
pause
exit /b 0

:failed
echo.
echo Build failed. See the error above.
pause
exit /b 1
