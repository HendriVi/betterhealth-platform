@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows_demo.ps1" -Action Update
if errorlevel 1 (
  echo.
  echo The app update did not finish. Your saved data was kept.
)
echo.
pause
endlocal
