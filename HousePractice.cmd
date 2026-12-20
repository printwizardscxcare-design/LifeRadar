@echo off
cd /d "%~dp0"
python house.py --practice
if errorlevel 1 pause
