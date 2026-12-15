@echo off
rem Builds dist\SolarLink.exe (one file). Run on Windows with Python 3.10+ installed.
cd /d "%~dp0"
python -m venv .venv-build
.venv-build\Scripts\pip install -r requirements.txt pyinstaller
.venv-build\Scripts\pyinstaller --noconfirm --onefile --windowed --name SolarLink --icon solarlink\web\icon.ico ^
  --add-data "solarlink\web;solarlink\web" ^
  --add-data "solarlink\definitions;solarlink\definitions" ^
  --hidden-import serial ^
  launcher.py
echo.
echo Done: dist\SolarLink.exe
pause
