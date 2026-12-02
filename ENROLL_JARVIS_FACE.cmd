@echo off
setlocal
cd /d "%~dp0"
set "JARVIS_PY=%USERPROFILE%\jarvis-handsfree-env\Scripts\python.exe"
if not exist "%JARVIS_PY%" (
  echo Python environment not found: %JARVIS_PY%
  pause
  exit /b 1
)
echo Close JARVIS ALL before enrolling so webcam is free.
"%JARVIS_PY%" "%~dp0jarvis_voice_desktop.py" --face-enroll
pause
