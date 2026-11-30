@echo off
setlocal
cd /d "%~dp0"
if not exist "backend\.venv\Scripts\python.exe" (
  echo Python environment missing. Run SETUP.bat for details.
  exit /b 1
)
"backend\.venv\Scripts\python.exe" "scripts\voice-test.py" %*
exit /b %errorlevel%
