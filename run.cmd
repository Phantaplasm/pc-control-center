@echo off
cd /d "%~dp0"
python main.py
if errorlevel 1 (
  echo.
  echo Ошибка запуска. Убедитесь, что установлен Python 3.10+ и доступен в PATH.
  pause
)
