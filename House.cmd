@echo off
cd /d "%~dp0"
python house.py
if errorlevel 1 pause
