@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title AgentHub - publish to GitHub (first time)
echo [%time%] Starting the publish script. Nothing is uploaded unless the safety scan passes.
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\publish.ps1" %*
echo.
echo [%time%] Finished with exit code %errorlevel%.
pause
endlocal
