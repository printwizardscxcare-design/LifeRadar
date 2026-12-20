@echo off
cd /d "%~dp0"
python mouseradar.py --demo
if errorlevel 1 pause
