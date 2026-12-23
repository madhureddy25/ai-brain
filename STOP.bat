@echo off
rem Double-click to stop every AI on this computer.
if exist "%USERPROFILE%\.aibrain\STOP.bat" (
  call "%USERPROFILE%\.aibrain\STOP.bat"
) else (
  python -m aibrain stop --why "STOP.bat"
  pause
)
