@echo off
rem Opens the monitor, starting it first if it is not already running.
rem The server gets its own window so that this one can close: Windows ignores a
rem shortcut's hotkey while the window that shortcut opened still exists.
set URL=http://localhost:8000

curl -s -f -o nul -m 2 %URL%/api/status && goto open
start "Laptop Monitor - close this window to stop" /min cmd /c ""%~dp0start.bat" & echo. & echo Laptop Monitor stopped. & pause"

for /l %%i in (1,1,180) do (
  curl -s -f -o nul -m 2 %URL%/api/status && goto open
  ping -n 2 127.0.0.1 >nul
)
echo Laptop Monitor did not start. See its window for the reason.
pause
exit /b 1

:open
start "" %URL%
