@echo off
setlocal
set "JARVIS_PY=%USERPROFILE%\jarvis-handsfree-env\Scripts\python.exe"
set "JARVIS_SCRIPT=%~dp0jarvis_handsfree_face.py"
if not exist "%JARVIS_PY%" (
  echo Missing hands-free Python environment: %JARVIS_PY%
  pause
  exit /b 1
)
if not exist "%JARVIS_SCRIPT%" (
  echo Put START_JARVIS_FACE.cmd beside jarvis_handsfree_face.py.
  pause
  exit /b 1
)
"%JARVIS_PY%" "%JARVIS_SCRIPT%" %*
echo.
echo JARVIS has stopped.
pause
