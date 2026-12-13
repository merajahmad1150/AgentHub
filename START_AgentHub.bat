@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title AgentHub
chcp 65001 >nul
set "ROOT=%CD%"
set "CACHE=%ROOT%\cache"
set "UV_CACHE_DIR=%CACHE%\uv"
set "UV_PYTHON_INSTALL_DIR=%ROOT%\python"
set "PIP_CACHE_DIR=%CACHE%\pip"
set "HF_HOME=%CACHE%\hf"
set "TORCH_HOME=%CACHE%\torch"
set "TMP=%CACHE%\tmp"
set "TEMP=%CACHE%\tmp"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
if not exist "%CACHE%\tmp" mkdir "%CACHE%\tmp"

echo [%time%] AgentHub launcher started in %ROOT%
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
    if errorlevel 1 (
        echo [%time%] The existing .venv is BROKEN: its Python is missing. Deleting it so setup can rebuild it.
        rmdir /s /q ".venv"
    )
)
if not exist ".venv\Scripts\python.exe" (
    echo [%time%] First run: running setup.bat
    call "%ROOT%\setup.bat" /auto
    if errorlevel 1 goto :fail
)
set "VER=?"
for /f "delims=" %%v in ('".venv\Scripts\python.exe" -c "from core.version import VERSION; print(VERSION)"') do set "VER=%%v"
echo [%time%] AgentHub version %VER%
echo [%time%] Starting AgentHub...
".venv\Scripts\python.exe" main.py %*
echo.
echo [%time%] AgentHub stopped with exit code %errorlevel%.
echo [%time%] Log files are in: %ROOT%\logs
goto :end
:fail
echo.
echo [%time%] SETUP FAILED. Scroll up for the exact error, then send the newest file from the logs folder or the error text.
:end
echo.
pause
endlocal
