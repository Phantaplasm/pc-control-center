@echo off
setlocal
cd /d "%~dp0"
echo.
echo [1/2] Building EXE with PyInstaller...
call build_onefile.cmd --no-pause
if errorlevel 1 (
  echo.
  echo Build failed.
  pause
  exit /b 1
)
echo.
echo [2/2] Packaging release archives...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_release.ps1"
if errorlevel 1 (
  echo.
  echo Packaging failed.
  pause
  exit /b 1
)
echo.
echo Done. See the new folder next to this file.
pause
