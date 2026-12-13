@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title AgentHub - push changes to GitHub
echo [%time%] Scanning and uploading your changes. Nothing is uploaded unless the safety scan passes.
if "%~1"=="" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "tools\push.ps1"
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "tools\push.ps1" -Message "%~1"
)
echo.
echo [%time%] Finished with exit code %errorlevel%.
pause
endlocal
