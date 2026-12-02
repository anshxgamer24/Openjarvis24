@echo off
setlocal
set "JARVIS_PY=%USERPROFILE%\jarvis-handsfree-env\Scripts\python.exe"
set "JARVIS_SCRIPT=%~dp0jarvis_desktop_control.py"
if not exist "%JARVIS_PY%" (
  echo Missing hands-free Python environment: %JARVIS_PY%
  pause
  exit /b 1
)
if not exist "%JARVIS_SCRIPT%" (
  echo Put START_JARVIS_DESKTOP.cmd beside jarvis_desktop_control.py.
  pause
  exit /b 1
)
"%JARVIS_PY%" "%JARVIS_SCRIPT%" %*
echo.
echo JARVIS has stopped.
pause
