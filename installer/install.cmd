@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0wizard.ps1" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0wizard.ps1" %*
  exit /b %ERRORLEVEL%
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo Installation finished with errors. Code: %RC%
  pause
)
exit /b %RC%
