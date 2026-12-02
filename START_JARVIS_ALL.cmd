@echo off
setlocal
cd /d "%~dp0"
set "JARVIS_PY=%USERPROFILE%\jarvis-handsfree-env\Scripts\python.exe"
if not exist "%JARVIS_PY%" (
  echo JARVIS Python environment missing: %JARVIS_PY%
  echo Read README_JARVIS_ALL.txt for setup.
  pause
  exit /b 1
)
if not exist "%~dp0jarvis_all_in_one.py" (
  echo This launcher must be in the SAME folder as jarvis_all_in_one.py.
  pause
  exit /b 1
)
"%JARVIS_PY%" -u "%~dp0jarvis_all_in_one.py" %*
echo.
echo JARVIS stopped. Press any key to close.
pause >nul
