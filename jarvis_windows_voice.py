"""OpenJarvis 1.0.4 voice chat with Windows' built-in text-to-speech.

Uses the user's existing OpenJarvis venv, Faster-Whisper microphone support,
and Ollama model. No Kokoro installation required. Windows PowerShell 5.1
and its System.Speech assembly are needed for spoken replies.

Launch (PowerShell):
  Use the Python interpreter inside your OpenJarvis virtual environment.

Press Enter to record a voice message; recording stops after silence.
Type /quit to exit. This is push-to-talk, not wake-word mode.
"""

from __future__ import annotations

import base64
import importlib
import subprocess
import sys


def speak_using_windows(text: str, console: object, session: object = None) -> None:
    """Read model output aloud, safely passed to PowerShell as Base64 text."""
    if not text or not text.strip():
        return

    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$s.Rate = -1;"
        "$s.Volume = 100;"
        "$male = $s.GetInstalledVoices() | Where-Object { "
        "$_.VoiceInfo.Gender -eq 'Male' } | Select-Object -First 1;"
        "if ($male) { $s.SelectVoice($male.VoiceInfo.Name) };"
        f"$bytes = [Convert]::FromBase64String('{encoded}');"
        "$words = [Text.Encoding]::UTF8.GetString($bytes);"
        "$s.Speak($words);"
    )
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            print("Windows voice failed:", completed.stderr.strip(), file=sys.stderr)
    except OSError as exc:
        print(f"Could not start Windows voice engine: {exc}", file=sys.stderr)


def main() -> None:
    try:
        chat_module = importlib.import_module("openjarvis.cli.chat_cmd")
    except ImportError as exc:
        sys.exit(
            "OpenJarvis isn't available in this Python environment. "
            "Use C:\\Users\\ANSH\\OpenJarvis\\.venv\\Scripts\\python.exe\n"
            f"Import error: {exc}"
        )

    # In OpenJarvis 1.0.4, chat_cmd imports 'speak' as a module-level symbol.
    # Override only this in-memory symbol for this process. No OpenJarvis files
    # or user configuration are modified.
    chat_module.speak = speak_using_windows
    print("JARVIS voice: Faster-Whisper + Ollama + Windows built-in speech")
    print("Press Enter to speak. Say your question; silence ends recording.")
    chat_module.chat.main(
        args=[
            "--voice",
            "--engine", "ollama",
            "--model", "qwen3.5:4b",
            "--agent", "none",
            "--system",
            "You are JARVIS, a concise, helpful voice assistant. "
            "Reply naturally in one or two short sentences. "
            "Never claim to have performed a computer action you did not perform.",
        ],
        prog_name="jarvis chat",
        standalone_mode=True,
    )


if __name__ == "__main__":
    main()
