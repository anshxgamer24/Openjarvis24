@echo off
setlocal
set "JARVIS_PY=%USERPROFILE%\jarvis-handsfree-env\Scripts\python.exe"
set "JARVIS_SCRIPT=%~dp0jarvis_handsfree_plus.py"
if not exist "%JARVIS_PY%" (
  echo No dedicated Jarvis Python environment was found at:
  echo %JARVIS_PY%
  echo Follow the setup commands from ChatGPT first.
  pause
  exit /b 1
)
if not exist "%JARVIS_SCRIPT%" (
  echo Keep START_JARVIS_PLUS.cmd and jarvis_handsfree_plus.py in the same folder.
  pause
  exit /b 1
)
"%JARVIS_PY%" "%JARVIS_SCRIPT%"
echo.
echo JARVIS has stopped.
pause
