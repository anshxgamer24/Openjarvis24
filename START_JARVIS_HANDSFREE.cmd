@echo off
setlocal
set "PY=%USERPROFILE%\OpenJarvis\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo OpenJarvis Python not found at:
  echo %PY%
  echo Install the OpenJarvis environment before running this launcher.
  pause
  exit /b 1
)
"%PY%" "%~dp0jarvis_handsfree.py"
echo.
echo JARVIS exited. Read any messages above if something failed.
pause
