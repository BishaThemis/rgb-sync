@echo off
rem Stops the hidden RGB Sync app (the one started at login).
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name like 'python%%'\" | Where-Object { $_.CommandLine -match 'RGB Sync\\rgbsync\\app\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; 'RGB Sync durduruldu.' }"
pause
