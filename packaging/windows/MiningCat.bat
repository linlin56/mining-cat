@echo off
rem Starts MiningCat from this folder: it opens in the browser. Keep this window open while you use it.
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
rem Only the packages of this folder: not those pip installed for the user (pip install --user, an older MiningCat).
set "PYTHONNOUSERSITE=1"
set "PATH=%~dp0ffmpeg\bin;%PATH%"
rem An update may replace this file while MiningCat runs: cmd.exe reads a .bat line by line as it goes, but a block
rem in parentheses whole, before running it.
(
  "%~dp0python\python.exe" -m miningcat.interfaces.web --port 5050 %*
  if errorlevel 1 pause
  exit /b
)
