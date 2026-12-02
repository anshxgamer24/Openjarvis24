"""Launch JARVIS voice + simultaneous webcam hand mouse + enrolled face status.

Voice and vision run at the same time, but ONLY vision opens the webcam.
This project is a launcher for the existing JARVIS scripts, not a server.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
VOICE_SCRIPT = ROOT / 'jarvis_voice_desktop.py'
FACE_MODEL = Path.home() / '.jarvis-face' / 'owner_face.yml'


def preflight() -> int:
    print('JARVIS ALL-IN-ONE — PRE-FLIGHT CHECK')
    print('Python:', sys.executable)
    required = ['cv2', 'mediapipe', 'pyautogui', 'numpy', 'sounddevice', 'faster_whisper']
    absent = [module for module in required if importlib.util.find_spec(module) is None]
    for module in required:
        print(f'  {module:17} {"MISSING" if module in absent else "installed"}')
    print('  enrolled face:', 'present' if FACE_MODEL.is_file() else 'not found (face personalization optional)')
    if not VOICE_SCRIPT.is_file():
        print('Missing voice script:', VOICE_SCRIPT)
        return 2
    if absent:
        print('Missing packages. See README_JARVIS_ALL.txt for safe installation steps.')
        return 2
    print('Dependencies found. Actual webcam/microphone behavior needs testing on this PC.')
    return 0


def stop_voice(child: subprocess.Popen) -> None:
    if child.poll() is not None:
        return
    print('Stopping voice assistant...', flush=True)
    try:
        child.terminate()
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait(timeout=3)
    except OSError as exc:
        print('Could not stop voice process:', exc)


def main() -> int:
    parser = argparse.ArgumentParser(description='JARVIS Voice + Hands + Face in one launch')
    parser.add_argument('--check', action='store_true', help='Verify modules and files, no microphone or camera opened')
    parser.add_argument('--no-face', action='store_true', help='Disable facial personalization, keep mouse and voice')
    parser.add_argument('--camera', type=int, default=None, help='Webcam index (default comes from JARVIS_HAND_CAMERA, usually 0)')
    args = parser.parse_args()
    check = preflight()
    if args.check or check:
        return check

    print('\n' + '='*63)
    print('   JARVIS — VOICE + FACE + HAND MOUSE (ONE WEBCAM)')
    print('='*63)
    print('Say "Jarvis" to use voice commands. Show an open palm to arm mouse.')
    print('Face status appears in the webcam preview (not a security lock).')
    print('Q or Esc in webcam preview stops BOTH. Ctrl+C here also stops BOTH.')
    print('Say "Jarvis, stop listening" to shut down the voice assistant and camera.')
    print('Mouse emergency stop: move physical mouse to extreme top-left corner.')
    print('Keep Ollama running. Headphones reduce wake-word feedback.\n')

    # Launch microphone/voice in a second process. Its --no-face is CRITICAL:
    # face recognition runs within the hand camera process to avoid contention.
    command = [sys.executable, '-u', str(VOICE_SCRIPT), '--no-face']
    flags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0) if os.name == 'nt' else 0
    try:
        voice = subprocess.Popen(command, cwd=str(ROOT), creationflags=flags)
    except OSError as exc:
        print('Could not launch voice assistant:', exc)
        return 2

    try:
        # Give an instantly failing voice subprocess time to exit before using webcam.
        time.sleep(0.5)
        if voice.poll() is not None:
            print(f'Voice assistant stopped immediately (exit code {voice.returncode}).')
            return 2
        from jarvis_vision_shared import run as run_vision
        return run_vision(should_stop=lambda: voice.poll() is not None,
                          camera_index=args.camera, enable_face=not args.no_face)
    except KeyboardInterrupt:
        print('\nStopped by Ctrl+C.')
        return 0
    finally:
        stop_voice(voice)
        print('JARVIS all-in-one stopped. Webcam and microphone sessions closed.')


if __name__ == '__main__':
    raise SystemExit(main())
