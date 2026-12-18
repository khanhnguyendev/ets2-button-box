@echo off
rem One-click start: deploy the latest plugin (rebuild if sources changed), then run the server.
title ETS2 Button Box
cd /d "%~dp0"

echo === Deploying plugin ===
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0plugin\deploy.ps1" -SkipIfRunning
if errorlevel 1 (
  echo.
  echo Plugin deploy FAILED - see the error above. The server was not started.
  pause
  exit /b 1
)

echo.
echo === Starting server ===
python "%~dp0server\server.py" %*
echo.
pause
