@echo off
rem Dev helper: stop RGB Sync started from source (python app.py) or the installed "RGB Sync.exe".
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { ($_.Name -like 'python*' -and $_.CommandLine -match 'rgbsync\\app\.py') -or $_.Name -eq 'RGB Sync.exe' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; 'RGB Sync stopped.' }"
pause
