@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo See SETUP.md to install Python and FFmpeg.
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" "%~dp0studio.py" %*
exit /b %errorlevel%
