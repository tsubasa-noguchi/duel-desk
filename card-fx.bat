@echo off
rem Double-click to start. To quit, press the quit button on the play screen (or Ctrl+C here).
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo First time: setting up. This takes a few minutes...
  py -3 -m venv .venv || python -m venv .venv || goto fail
  ".venv\Scripts\python.exe" -m pip install -e . || goto fail
)
".venv\Scripts\python.exe" -m card_fx %*
if errorlevel 1 pause
exit /b
:fail
echo Setup failed. Please install Python 3.12 or later from https://www.python.org/ and try again.
pause
exit /b 1
