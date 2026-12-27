@echo off
setlocal
cd /d "%~dp0"
"%~dp0runtime\python.exe" -B -s "%~dp0U2-launch.py" %*
if errorlevel 1 pause
