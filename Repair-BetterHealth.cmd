@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows_demo.ps1" -Action Repair
if errorlevel 1 (
  echo.
  echo The local connection repair did not finish. Your saved data was kept.
)
echo.
pause
endlocal
