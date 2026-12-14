@echo off
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --name PCControlCenter --icon app.ico --version-file version_info.txt --add-data "app.ico;." main.py
if errorlevel 1 (
  echo.
  echo Build failed.
  pause
  exit /b 1
)
echo.
echo Build complete: dist\PCControlCenter.exe
if /i not "%~1"=="--no-pause" pause
