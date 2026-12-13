@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title AgentHub setup
chcp 65001 >nul
set "AUTO=0"
if /i "%~1"=="/auto" set "AUTO=1"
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
set "STEP=start"
for %%d in (uv pip hf torch tmp) do if not exist "%CACHE%\%%d" mkdir "%CACHE%\%%d"
echo [%time%] AgentHub setup in %ROOT%
echo [%time%] Everything (Python, packages, caches, temp) stays inside this folder.

set "STEP=1/6 find or install uv"
echo [%time%] STEP 1/6  Looking for uv
set "UV="
where uv >nul 2>nul && set "UV=uv"
if not defined UV if exist "%ROOT%\bin\uv\uv.exe" set "UV=%ROOT%\bin\uv\uv.exe"
if defined UV goto :uvready
echo [%time%]   uv not found: downloading it into %ROOT%\bin\uv (small download)
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $env:UV_INSTALL_DIR='%ROOT%\bin\uv'; $env:UV_NO_MODIFY_PATH='1'; irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 goto :fail
for /r "%ROOT%\bin\uv" %%f in (uv.exe) do if exist "%%f" set "UV=%%f"
if not defined UV goto :fail
:uvready
echo [%time%]   using uv: %UV%

set "STEP=2/6 create virtual environment"
echo [%time%] STEP 2/6  Creating the virtual environment (.venv) with Python 3.12
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
    if errorlevel 1 (
        echo [%time%]   the existing .venv is BROKEN: its Python is missing. Rebuilding it.
        rmdir /s /q ".venv"
    )
)
if exist ".venv\Scripts\python.exe" (
    echo [%time%]   .venv already exists: keeping it
) else (
    "%UV%" venv .venv --python 3.12
    if errorlevel 1 goto :fail
)

set "STEP=3/6 install packages"
echo [%time%] STEP 3/6  Installing packages from requirements.txt
"%UV%" pip install -r requirements.txt --python ".venv\Scripts\python.exe"
if errorlevel 1 goto :fail

set "STEP=4/6 create folders"
echo [%time%] STEP 4/6  Creating data and logs folders
if not exist "data" mkdir "data"
if not exist "logs" mkdir "logs"

set "STEP=5/6 pre-flight"
echo [%time%] STEP 5/6  Pre-flight check
".venv\Scripts\python.exe" tools\preflight.py
echo [%time%]   (pre-flight exit code %errorlevel%: MISSING rows are explained above)

set "STEP=6/6 finished"
echo.
echo [%time%] SETUP FINISHED.
echo [%time%] Start AgentHub with this command:   "%ROOT%\START_AgentHub.bat"
if "%AUTO%"=="0" pause
endlocal
exit /b 0

:fail
echo.
echo [%time%] ######## SETUP FAILED at step %STEP% ########
echo [%time%] Scroll up: the lines just above show the exact error.
echo [%time%] Likely causes: no internet, antivirus/firewall blocking downloads, no free disk space, or special characters in the folder path.
echo [%time%] Fix that and run setup.bat again: finished steps are skipped. Paste the error lines into the chat if you need help.
if "%AUTO%"=="0" pause
endlocal
exit /b 1
