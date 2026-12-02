@echo off
setlocal
set "PY=%USERPROFILE%\jarvis-handsfree-env\Scripts\python.exe"
if not exist "%PY%" (
  echo Dedicated JARVIS Python environment not found:
  echo %PY%
  echo First run the setup commands provided with the script.
  pause
  exit /b 1
)
"%PY%" "%~dp0jarvis_handsfree_standalone.py"
echo.
echo JARVIS exited. Read any error messages above if it failed.
pause
