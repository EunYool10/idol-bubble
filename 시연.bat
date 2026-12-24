@echo off
chcp 65001 >nul
title Pulse Demo
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Install it from https://www.python.org
  pause
  exit /b
)
if not defined APP_MODE set APP_MODE=development
python server.py --open --demo
pause
