@echo off
cd /d "%~dp0"
python lab.py --practice --port 8766
if errorlevel 1 pause
