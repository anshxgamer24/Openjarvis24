r"""Hands-free, locally processed JARVIS for Windows.

Say "Jarvis" -> hear "Yes, sir?" -> ask your question -> hear the answer.

Uses your EXISTING OpenJarvis .venv's Faster-Whisper backend for recognition,
Ollama (qwen3.5:4b) for answers, and Windows System.Speech for output.
No Kokoro, API server, port 8000, or extra wake-word download is required.

IMPORTANT: This is a separate hands-free application, not a change to the
OpenJarvis desktop UI. It listens while this program runs. Ctrl+C stops it.
Audio is processed locally; OpenJarvis's Whisper backend briefly writes a
transcription file to the Windows temp folder and removes it afterwards.

Run (PowerShell):
  & "$env:USERPROFILE\OpenJarvis\.venv\Scripts\python.exe" "C:\path\jarvis_handsfree.py"
Optional: --test-voice (test Windows speakers without starting the microphone)
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

MODEL = "qwen3.5:4b"
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
WAKE_PATTERN = re.compile(r"\bjarvis\b", flags=re.IGNORECASE)
EXIT_PATTERN = re.compile(
    r"\b(stop listening|go offline|shut down|shutdown|exit|goodbye)\b",
    flags=re.IGNORECASE,
)
SYSTEM_PROMPT = (
    "You are JARVIS, a helpful, calm, concise voice assistant on a Windows PC. "
    "Speak naturally and usually answer in one or two short sentences. "
    "Do not use Markdown or code fences in ordinary spoken answers. "
    "You cannot control programs or inspect the PC in this mode; "
    "never claim to have taken an action you cannot actually perform."
)


def speak(text: str) -> bool:
    """Speak via the user's built-in Windows voices (no cloud TTS)."""
    if not text.strip():
        return True
    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$v=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$v.Rate=-1;"
        "$v.Volume=100;"
        "$male=$v.GetInstalledVoices() | Where-Object "
        "{ $_.VoiceInfo.Gender -eq 'Male' } | Select-Object -First 1;"
        "if ($male) { $v.SelectVoice($male.VoiceInfo.Name) };"
        "$msg=[Text.Encoding]::UTF8.GetString("
        f"[Convert]::FromBase64String('{encoded}'));"
        "$v.Speak($msg);"
        "$v.Dispose();"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        if result.returncode:
            print("[Speaker error]", result.stderr.strip(), file=sys.stderr)
            return False
        return True
    except (OSError, subprocess.TimeoutExpired) as exc:
        print("[Speaker error]", exc, file=sys.stderr)
        return False


def get_recognizer():
    """Use precisely the local Whisper backend known to work in OpenJarvis."""
    try:
        from openjarvis.cli._voice_chat import VoiceSession
    except ImportError as exc:
        raise RuntimeError(
            "OpenJarvis is missing. Launch this file with "
            "C:\\Users\\ANSH\\OpenJarvis\\.venv\\Scripts\\python.exe"
        ) from exc
    recognizer = VoiceSession().get_stt_backend()
    if recognizer is None:
        raise RuntimeError(
            "No local speech backend found. Use your OpenJarvis .venv "
            "and verify Faster-Whisper is installed there."
        )
    return recognizer


def recognize_once(recognizer, *, wake: bool, threshold: int) -> str:
    """Wait for a spoken phrase, stop on silence, then locally transcribe it."""
    from openjarvis.speech.voice_io import record_until_silence

    # Use OpenJarvis's same tested recording path and microphone settings.
    audio = record_until_silence(
        silence_threshold=threshold,
        silence_seconds=0.9 if wake else 1.3,
        startup_silence_seconds=5.0 if wake else 8.0,
        max_seconds=7.0 if wake else 22.0,
    )
    # On idle microphones, the recorder exits after startup silence. Avoid
    # heavy Whisper processing on completely silent audio.
    import io
    import wave
    import numpy as np

    with wave.open(io.BytesIO(audio), "rb") as wav:
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
    if samples.size == 0 or int(np.max(np.abs(samples.astype(np.int32)))) < threshold * 2:
        return ""

    result = recognizer.transcribe(audio, format="wav", language="en")
    return (result.text or "").strip()


def ask_ollama(question: str, history: list[dict], *, model: str) -> str:
    """Ask the installed local Ollama model; preserve a short conversation."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history[-12:])
    messages.append({"role": "user", "content": question})
    data = json.dumps(
        {
            "model": model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {"num_predict": 150},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        OLLAMA_URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(
            "Cannot reach Ollama. Open the Ollama app or run 'ollama serve', "
            "and confirm the model is installed with 'ollama list'."
        ) from exc

    answer = str(payload.get("message", {}).get("content", "")).strip()
    # Hide a model's optional internal thinking tags from speech playback.
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S | re.I).strip()
    if not answer:
        answer = "I'm unable to form an answer right now. Please try again."
    history.append({"role": "user", "content": question})
    history.append({"role": "assistant", "content": answer})
    if len(history) > 24:
        del history[:-24]
    return answer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Say "Jarvis", hear "Yes, sir?", ask a question, hear the reply.'
    )
    parser.add_argument("--model", default=MODEL, help="Installed Ollama model")
    parser.add_argument(
        "--threshold", type=int, default=500,
        help="Microphone silence threshold (default: 500; lower if too quiet)",
    )
    parser.add_argument(
        "--test-voice", action="store_true", help="Test Windows speaker output only"
    )
    args = parser.parse_args(argv)
    if args.test_voice:
        success = speak("Hello sir. Jarvis voice system is online.")
        return 0 if success else 1
    if args.threshold < 50:
        parser.error("--threshold must be at least 50")

    print("=" * 54)
    print("  JARVIS HANDS-FREE | Whisper + Ollama + Windows TTS")
    print("=" * 54)
    print('Say "Jarvis" (or "Hey Jarvis") to activate.')
    print('After "Yes, sir?", speak your question and pause.')
    print('Say "Jarvis", then "stop listening" to quit.')
    print('Or press Ctrl+C at any time.')
    print("Microphone listening is LOCAL and active while this script runs.")
    print("Tip: use headphones to reduce speaker/microphone feedback.\n")

    print("Loading your working OpenJarvis speech backend...")
    try:
        recognizer = get_recognizer()
    except Exception as exc:
        print("[Speech setup error]", exc, file=sys.stderr)
        return 1
    print("Speech backend:", getattr(recognizer, "backend_id", "ready"))
    print("Waiting for the wake word...\n")

    history: list[dict] = []
    failures = 0
    try:
        while True:
            try:
                wake_text = recognize_once(recognizer, wake=True, threshold=args.threshold)
                failures = 0
            except Exception as exc:
                failures += 1
                print("[Microphone / transcription error]", exc, file=sys.stderr)
                if failures >= 3:
                    print("Repeated microphone errors. Check Windows microphone permissions.")
                    return 1
                time.sleep(1)
                continue
            if not wake_text:
                continue
            print("[Heard]", wake_text)
            if not WAKE_PATTERN.search(wake_text):
                continue

            print("JARVIS: Yes, sir?")
            speak("Yes, sir?")
            # The microphone isn't recording while JARVIS speaks, preventing
            # most self-activation from speaker output.
            time.sleep(0.2)
            print("Listening for your question...")
            try:
                question = recognize_once(recognizer, wake=False, threshold=args.threshold)
            except Exception as exc:
                print("[Question recording failed]", exc, file=sys.stderr)
                continue
            if not question:
                print("Didn't hear a question. Waiting for 'Jarvis' again.\n")
                continue
            print("YOU:", question)
            if EXIT_PATTERN.search(question):
                print("JARVIS: Going offline, sir.")
                speak("Going offline, sir.")
                break
            print("JARVIS is thinking...")
            try:
                answer = ask_ollama(question, history, model=args.model)
            except RuntimeError as exc:
                print("[AI error]", exc, file=sys.stderr)
                speak("Sorry sir, my local AI engine isn't responding.")
                print("Waiting for 'Jarvis' again.\n")
                continue
            print("JARVIS:", answer)
            speak(answer)
            time.sleep(0.3)
            print("\nWaiting for 'Jarvis' again...\n")
    except KeyboardInterrupt:
        print("\nJARVIS stopped with Ctrl+C.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
