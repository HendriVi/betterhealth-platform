@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows_demo.ps1" -Action Start
if errorlevel 1 (
  echo.
  echo BetterHealth could not start. Read the message above; your saved data was kept.
  pause
)
endlocal
