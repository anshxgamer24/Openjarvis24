JARVIS HAND-GESTURE MOUSE - Windows / Python 3.13
================================================
This is a separate webcam-based mouse controller. It can be used alongside
JARVIS voice commands, as long as only one program is using the webcam.
No images or videos are recorded or saved by this script.

SETUP (PowerShell)
1. Extract jarvis_hand_mouse.py and START_JARVIS_HAND_MOUSE.cmd into:
      C:\Users\ANSH\OpenJarvis
2. Add hand tracking to your EXISTING hands-free Python environment:
      uv pip install --python "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "mediapipe==0.10.32" pyautogui
   Your prior face-recognition setup should already provide OpenCV. If you
   get "No module named cv2", install opencv-contrib-python.
3. Run the launcher START_JARVIS_HAND_MOUSE.cmd (or see below).
   The first run downloads Google's official hand_landmarker.task model (~8MB).
   Internet is needed only for this one-time model download (and installation).
   If the download fails, the program prints the exact official URL: save the
   file as C:\Users\ANSH\OpenJarvis\hand_landmarker.task.

RUN VIA POWERSHELL
   & "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "$env:USERPROFILE\OpenJarvis\jarvis_hand_mouse.py"

GESTURES (show one upright hand clearly in the camera)
- OPEN PALM for 1.2 seconds: toggle between ACTIVE and PAUSED.
- INDEX FINGER ONLY: move mouse pointer.
- THUMB + INDEX PINCH, release quickly: LEFT CLICK.
- Hold THUMB + INDEX PINCH for at least 0.75 seconds: hold/DRAG.
- THUMB + MIDDLE PINCH: RIGHT CLICK.
- INDEX + MIDDLE fingers extended: SCROLL by moving them up/down.

SAFETY / CONTROL
- Starts PAUSED. Show your open palm 1.2 s to enable.
- To disable immediately, lower the hand out of the camera view (halts new
  actions). For persistent pause, hold OPEN PALM again 1.2s.
- Press Q or Esc in webcam window to quit. Ctrl+C in terminal also stops.
- PyAutoGUI emergency failsafe: move PHYSICAL mouse to top-left corner.
- The script does not grant JARVIS unrestricted access, and does not run
  arbitrary commands or alter computer security settings.

LIMITATIONS
- Camera brightness, hand angle and frame rate affect gesture accuracy.
- Requires webcam access, a MediaPipe model, and an active preview window.
- The application has not been tested on your actual Windows webcam.
- Another webcam app may cause a conflict; close it or disable its camera.
