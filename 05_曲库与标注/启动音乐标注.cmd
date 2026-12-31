@echo off
cd /d "%~dp0"
python -B annotate.py --open
if errorlevel 1 pause
