@echo off
cd /d "%~dp0"
python lab.py --port 8767
if errorlevel 1 pause
