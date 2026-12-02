JARVIS HAND MOUSE - FASTER POINTER UPDATE
=======================================

WHAT CHANGED
- Faster cursor tracking: reduced smoothing lag.
- Default pointer sensitivity is 1.5x instead of 1.0x.
- While webcam preview is focused, press + to speed up or - to slow down.
- Current Speed and FPS are displayed in the webcam preview.
- Webcam buffering is reduced where supported.

INSTALL
1. Stop the current hand mouse (Q/Esc in webcam window).
2. Make a backup of the old jarvis_hand_mouse.py.
3. Extract this ZIP into C:\Users\ANSH\OpenJarvis
   Choose Replace for jarvis_hand_mouse.py.
4. Keep your existing Python environment and MediaPipe installation.
5. Start with START_JARVIS_HAND_MOUSE.cmd, or PowerShell:
   & "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "$env:USERPROFILE\OpenJarvis\jarvis_hand_mouse.py"

SPEED SETTINGS
- Default is 1.5x. Press + (or =) to increase by 0.2, - to decrease by 0.2.
- Available range: 0.8x-2.5x.
- To set starting speed to 1.9x in PowerShell before launching:
   $env:JARVIS_HAND_SPEED = "1.9"
- The speed setting is temporary for that run.

GESTURES
- Open palm for 1.2 seconds: enable/pause.
- Index finger only: move pointer.
- Quick thumb/index pinch and release: left click.
- Hold thumb/index pinch: drag.
- Thumb/middle pinch: right click.
- Two upright fingers moving vertically: scroll.

SAFETY
- Starts PAUSED.
- Press Q or Esc in the preview window to quit.
- Use the physical mouse to move into top-left corner for PyAutoGUI failsafe.
- No webcam recordings are saved.

PERFORMANCE
If FPS is consistently under ~10-15, the cursor may still feel slow
because the camera and hand model are not processing enough frames.
Try more light, closing other webcam apps, and plugging in your laptop.

The script's Python syntax and cursor calculations were tested, but it
has not been tested on your specific Windows webcam.
