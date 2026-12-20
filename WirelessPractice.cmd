@echo off
cd /d "%~dp0"
python wireless.py --practice
if errorlevel 1 pause
