@echo off
rem Start the regex-change web interface. Double-click this file, or run: run.bat [PORT]
rem It uses the project's .venv, never installs anything, and keeps this window open
rem so that messages stay visible. Press Ctrl+C to stop the server.
setlocal
cd /d "%~dp0"
title regex-change
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" goto :no_venv

"%PY%" "%~dp0scripts\run_local.py" %*
set "RC=%ERRORLEVEL%"
goto :finish

:no_venv
echo regex-change cannot start: the Python environment .venv was not found in
echo   %~dp0
echo To set it up, open a terminal in the project folder and run:
echo     py -3 -m venv .venv
echo     .venv\Scripts\python.exe -m pip install -e ".[dev]"
echo See HOW_TO_RUN.md for details.
set "RC=3"

:finish
echo.
if not "%RC%"=="0" echo regex-change ended with exit code %RC%.
echo Press any key to close this window.
pause >nul
exit /b %RC%
