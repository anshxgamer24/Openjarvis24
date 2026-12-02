JARVIS Desktop Control — Windows Voice Assistant
================================================
This upgrade builds on JARVIS Hands-Free + optional local face recognition.
It uses Windows System.Speech for spoken replies, Faster-Whisper for speech
recognition, Ollama for questions, and PyAutoGUI for a small APPROVED set of
Windows desktop commands. It does NOT give the AI unrestricted PC access.

SETUP
1. Extract jarvis_desktop_control.py and START_JARVIS_DESKTOP.cmd directly
   into C:\Users\ANSH\OpenJarvis (or another folder, together).
2. Ensure you already have the independent JARVIS Python environment:
   C:\Users\ANSH\jarvis-handsfree-env\Scripts\python.exe
3. Install only the new desktop automation dependency (once):
   uv pip install --python "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" pyautogui
4. Keep Ollama running, with qwen3.5:4b available.
5. Double-click START_JARVIS_DESKTOP.cmd, or run:
   & "$env:USERPROFILE\jarvis-handsfree-env\Scripts\python.exe" "$env:USERPROFILE\OpenJarvis\jarvis_desktop_control.py"

VOICE EXAMPLES (start with "Jarvis")
- Open Chrome / Open Microsoft Edge / Open YouTube
- Open Windows Settings / Open Task Manager
- Open VS Code / Open Calculator / Open Documents
- Switch window / Minimize window / Maximize window / Show desktop
- New tab / Refresh page / Go back / Scroll down / Scroll up
- Volume up / Volume down / Mute
- Pause music / Next song / Previous song
- Take a screenshot (saves locally in Pictures\JarvisScreenshots)
- Type Hello world / Paste / Close tab / Close window

SAFETY
- The commands Type/Paste/Close tab/Close window require you to SAY "confirm".
  Anything else cancels them. Typing does not automatically press Enter.
- Sensitive actions such as arbitrary terminal commands, file deletion,
  sending messages, password handling, payment, or account changes are disabled.
- Face recognition is optional and only personalizes the greeting; it is not
  secure authorization. A photo may be able to fool it.
- Mic audio is processed locally. Browser searches naturally use the Internet.
- Raise the mouse pointer to the upper LEFT corner to trigger the PyAutoGUI
  failsafe if the automation does something unexpected.
- To quit, say "Jarvis, stop listening", or press Ctrl+C in the console.
- For wake-word-only testing, use --diagnose-wake.
- To test parser safely with no mic or apps, run --self-test.

OPTIONAL FACE COMMANDS
--face-enroll / --face-test / --face-delete / --no-face

NOTES
Not every program uses the same shortcuts; desktop actions target the
currently active window. Browser media play/pause behavior varies by app.
Install and test on your Windows computer; these tests do not validate actual
microphone, camera, or Windows UI automation behavior.
