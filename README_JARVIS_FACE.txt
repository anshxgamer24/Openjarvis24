JARVIS Face Recognition Upgrade (Windows, local)
================================================

REQUIREMENTS
- Your existing working jarvis-handsfree-env Python virtual environment.
- Ollama running locally, with the model used by JARVIS (currently qwen3.5:4b).
- A webcam and Windows camera permission enabled for desktop apps.

INSTALL OPENCV INTO YOUR EXISTING HANDS-FREE ENVIRONMENT
In PowerShell:

uv pip install --python "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" opencv-contrib-python

Check:
& "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" -c "import cv2; print('cv2.face ready:', hasattr(cv2, 'face'))"

IMPORTANT: Use opencv-contrib-python, NOT opencv-python or headless variants.
If another OpenCV package is installed in this same environment, uninstall that one before installing the contrib package.

SETUP
1. Copy jarvis_handsfree_face.py and START_JARVIS_FACE.cmd to:
   C:\Users\ANSH\OpenJarvis\
2. Enroll one consenting face using:
   & "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "$env:USERPROFILE\OpenJarvis\jarvis_handsfree_face.py" --face-enroll
3. Press SPACE in the camera window to start enrollment. Move your head slightly as it collects 50 samples. Press Q to cancel.
4. Start JARVIS normally by double-clicking START_JARVIS_FACE.cmd, or with:
   & "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "$env:USERPROFILE\OpenJarvis\jarvis_handsfree_face.py"

FACE OPTIONS
  --face-test    Check whether JARVIS recognizes the enrolled face.
  --face-delete  Delete the saved local face template.
  --no-face      Start without opening the webcam.
  --camera 1     Use a second webcam (if the default camera 0 doesn't work).

LOCAL DATA
- Biometric template: C:\Users\ANSH\.jarvis-face\owner_face.yml
- Raw enrollment images are used in memory only and aren't saved.
- To remove the template, run with --face-delete.
- The camera is only used during enrollment or the brief startup face check, not continuously.

PRIVACY & SECURITY
- Enroll only your own face or someone who has given permission.
- A local face match is NOT a secure login or access-control mechanism; a photograph may fool it.
- If face recognition fails or is skipped, JARVIS continues running in voice mode.
- If the webcam is unavailable, enable camera permission in Windows Settings > Privacy & security > Camera.

TESTING
Python syntax and pre-existing command parser checks were verified.
Webcam recognition must be tested on your PC.
