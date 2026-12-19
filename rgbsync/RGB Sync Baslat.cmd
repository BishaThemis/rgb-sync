@echo off
title RGB Sync
cd /d "%~dp0"
tasklist /FI "IMAGENAME eq SUKI TKL RGB.exe" | find /I "SUKI" >nul && (
  echo SUKI TKL RGB acik. Klavyeyle cakismamasi icin once onu kapat.
  pause
  exit /b 1
)
python app.py
pause
