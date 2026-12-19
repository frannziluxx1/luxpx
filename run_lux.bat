@echo off
rem Start LUX from source (after setup_windows.ps1)
cd /d %~dp0
start "" .venv\Scripts\pythonw.exe main.py --minimized
