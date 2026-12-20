@echo off
rem Dev helper: run RGB Sync from source in a console window (from the repo, not the installed app).
title RGB Sync
cd /d "%~dp0..\rgbsync"
tasklist /FI "IMAGENAME eq SUKI TKL RGB.exe" | find /I "SUKI" >nul && (
  echo SUKI TKL RGB is open. Close it first so it does not fight over the keyboard.
  pause
  exit /b 1
)
python app.py %*
pause
