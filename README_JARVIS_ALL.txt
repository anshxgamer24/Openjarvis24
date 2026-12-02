JARVIS ALL-IN-ONE (Windows)
===========================
ONE LAUNCHER = voice JARVIS + hand-controlled mouse + optional live face match.

HOW THIS FIXES CAMERA CONFLICTS
------------------------------
The voice module uses microphone and Ollama (NO webcam).
The vision module opens the webcam ONCE and runs BOTH hand landmarks and
face recognition on its frames. The old face script must not run separately.
A single startup launcher manages shutdown of both modules.

INSTALL (if your independent hands-free Python environment already works,
there is no need to reinstall working dependencies):
1. Extract ALL files in this ZIP directly into C:\Users\ANSH\OpenJarvis
   (or keep them together in another directory).
2. Quit your previous hand mouse, face-check and voice scripts before starting.
   Close other camera-using apps. Keep Ollama running with qwen3.5:4b installed.
3. Run the dependency check:
   & "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "$env:USERPROFILE\OpenJarvis\jarvis_all_in_one.py" --check
4. If packages are MISSING, install them with:
   uv pip install --python "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "mediapipe==0.10.32" "opencv-contrib-python==4.13.0.92" pyautogui "faster-whisper==1.2.1" "av<19" sounddevice numpy
5. Double-click START_JARVIS_ALL.cmd
   OR run:
   & "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "$env:USERPROFILE\OpenJarvis\jarvis_all_in_one.py"
6. You should see the camera preview and hear/see JARVIS voice startup.

FACE ENROLLMENT (ONE TIME)
--------------------------
If you already enrolled your face earlier, the existing local template
C:\Users\ANSH\.jarvis-face\owner_face.yml will be reused automatically.
If you never enrolled your face: CLOSE JARVIS ALL and double-click
ENROLL_JARVIS_FACE.cmd, or run:
& "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "$env:USERPROFILE\OpenJarvis\jarvis_voice_desktop.py" --face-enroll
Press Space in enrollment webcam view and gently adjust your head while
samples are captured. Enroll only your own face or someone with permission.
Camera view shows FACE: ENROLLED FACE MATCH when it matches your template.
Face matching is for a fun personalized status, NOT authentication/security;
a photo may fool it and it can miss genuine faces. It NEVER grants more access.
The script does not save live webcam frames or microphone recordings; the
previously enrolled face TEMPLATE remains stored in .jarvis-face until deleted.
To delete the face template, close JARVIS ALL and run:
& "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "$env:USERPROFILE\OpenJarvis\jarvis_voice_desktop.py" --face-delete

CONTROLS (run together)
-----------------------
VOICE: "Jarvis", wait for "Yes, sir?", then "Open Chrome" or "Open YouTube".
       General questions use Ollama; allowed PC commands ask confirmation
       before sensitive actions.
HAND:  open palm ~1.2 sec arms/disarms mouse control.
       point index finger = move, pinch thumb+index = click,
       hold pinch = drag, thumb+middle = right-click,
       index+middle fingers raised + vertical movement = scroll.
       + / - in webcam preview adjusts pointer speed (default 1.5x).
FACE:  matching status is periodically shown in SAME hand-camera preview.
       The webcam is never opened by voice process.
QUIT:  Q or Esc IN THE WEBCAM PREVIEW stops BOTH hand and voice processes.
       Ctrl+C in the PowerShell launcher also stops BOTH.
       "Jarvis, stop listening" exits voice and the camera follows.
PAUSE: Open palm 1.2 sec pauses the hand mouse (voice continues).
FAILSAFE: Move your physical mouse to screen's extreme top-left corner.

PERFORMANCE & PRIVACY
---------------------
Both AI models can temporarily use the CPU at the same time. With ~16GB RAM,
expect some slowdown during voice transcription; use good lighting and avoid
other heavy apps. Face recognition runs only every ~0.65s so it uses less CPU.
No face model used? Start with --no-face to save CPU.
This is a prototype. It can mishear commands and misidentify faces; never use
face matching as a login or as authorization for risky actions.
Use headphones to prevent JARVIS's speaker output from retriggering the mic.
Keep Windows microphone and camera permissions enabled for trusted desktop apps.

IMPORTANT
---------
This setup does not require starting another OpenJarvis API server on port 8000.
It uses your WORKING independent hands-free voice/Ollama setup directly.
Only one copy of JARVIS ALL should be running at a time.
