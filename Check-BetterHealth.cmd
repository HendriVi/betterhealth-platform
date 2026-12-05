@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows_demo.ps1" -Action Diagnose -NoBrowser
echo.
pause
endlocal
