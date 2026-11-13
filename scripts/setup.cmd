@echo off
cd /d "%~dp0\.."
py -3 scripts\check_environment.py
if errorlevel 1 exit /b 1
py -3 scripts\verify.py
if errorlevel 1 exit /b 1
echo Environment ready. Run claude, then type Start implementing.
