@echo off
setlocal
set "JARVIS_PY=%USERPROFILE%\jarvis-handsfree-env\Scripts\python.exe"
set "JARVIS_SCRIPT=%~dp0jarvis_hand_mouse.py"
if not exist "%JARVIS_PY%" (
  echo Missing JARVIS Python environment: %JARVIS_PY%
  pause
  exit /b 1
)
if not exist "%JARVIS_SCRIPT%" (
  echo Keep START_JARVIS_HAND_MOUSE.cmd in the same folder as jarvis_hand_mouse.py.
  pause
  exit /b 1
)
"%JARVIS_PY%" "%JARVIS_SCRIPT%"
echo.
echo Hand mouse has stopped.
pause
