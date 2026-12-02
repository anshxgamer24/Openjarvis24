"""Hands-free local voice assistant for Windows: Whisper + Ollama + Windows TTS.

Saying "Jarvis" starts a conversation. This is a separate program from the
OpenJarvis desktop app so desktop dependency sync cannot uninstall its packages.

Requirements (install in its dedicated venv):
    faster-whisper==1.2.1  av<19  sounddevice>=0.5  numpy>=1.24

Start with:
    <dedicated-venv>\\Scripts\\python.exe jarvis_handsfree_standalone.py

Your microphone is active ONLY while this script is running. Transcription and
model responses run locally (Whisper, Ollama); the first Whisper model load may
need to download model files. Audio is not saved to disk by this script.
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
OLLAMA_API = "http://127.0.0.1:11434/api/chat"
WAKE_PATTERN = re.compile(r"\bjarvis\b", re.IGNORECASE)
EXIT_PATTERN = re.compile(
    r"\b(?:stop listening|go offline|shut down|shutdown|exit|goodbye)\b",
    re.IGNORECASE,
)
SYSTEM_PROMPT = (
    "You are JARVIS, a courteous, calm, concise voice assistant on a Windows PC. "
    "Use natural spoken English. Keep answers brief unless the user asks for detail. "
    "Don't use Markdown in responses. "
    "You cannot inspect the computer or control applications in this prototype; "
    "don't imply you have performed an action you haven't performed."
)


def speak(message: str) -> bool:
    """Speak with Windows System.Speech; prefer an installed male voice."""
    if not message.strip():
        return True
    encoded = base64.b64encode(message.encode("utf-8")).decode("ascii")
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$v=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$v.Rate=-1; $v.Volume=100;"
        "$male=$v.GetInstalledVoices() | Where-Object "
        "{ $_.VoiceInfo.Gender -eq 'Male' } | Select-Object -First 1;"
        "if ($male) { $v.SelectVoice($male.VoiceInfo.Name) };"
        "$msg=[Text.Encoding]::UTF8.GetString("
        f"[Convert]::FromBase64String('{encoded}'));"
        "$v.Speak($msg); $v.Dispose();"
    )
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print("[Windows voice error]", exc, file=sys.stderr)
        return False
    if proc.returncode:
        print("[Windows voice error]", proc.stderr.strip(), file=sys.stderr)
        return False
    return True


def record_phrase(*, threshold: int, wake: bool):
    """Capture one phrase at 16 kHz, mono, until silence. Return float32 samples."""
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError as exc:
        raise RuntimeError(
            "Microphone dependencies are missing from the hands-free environment. "
            "Install sounddevice and numpy in that environment."
        ) from exc

    sample_rate = 16000
    chunk_size = 1024
    max_seconds = 8 if wake else 25
    start_silence_seconds = 5 if wake else 9
    end_silence_seconds = 1.0 if wake else 1.4
    seen_speech = False
    silence_count = 0
    blocks: list[bytes] = []
    has_volume = False

    with sd.RawInputStream(
        samplerate=sample_rate, channels=1, dtype="int16", blocksize=chunk_size,
    ) as stream:
        for i in range(int(max_seconds * sample_rate / chunk_size)):
            raw, overflowed = stream.read(chunk_size)
            if overflowed:
                print("[Microphone] Audio overflow; try closing other audio apps.")
            data = bytes(raw)
            blocks.append(data)
            pcm = np.frombuffer(data, dtype="<i2").astype(np.float32)
            rms = float(np.sqrt(np.mean(pcm * pcm)))
            if rms >= threshold:
                seen_speech = True
                has_volume = True
                silence_count = 0
            elif seen_speech:
                silence_count += 1
                if silence_count >= int(end_silence_seconds * sample_rate / chunk_size):
                    break
            elif i >= int(start_silence_seconds * sample_rate / chunk_size):
                break

    if not has_volume:
        return None
    samples = np.frombuffer(b"".join(blocks), dtype="<i2").astype(np.float32) / 32768.0
    return samples


class Recognizer:
    def __init__(self, whisper_model: str):
        try:
            from faster_whisper import WhisperModel
        except Exception as exc:
            raise RuntimeError(
                "Faster-Whisper could not be imported in the dedicated environment: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        try:
            self.model = WhisperModel(
                whisper_model, device="cpu", compute_type="int8", num_workers=1,
            )
        except Exception as exc:
            raise RuntimeError(
                "Whisper model could not load. The first run may need an internet "
                f"connection to download the model. Details: {exc}"
            ) from exc

    def transcribe(self, samples) -> str:
        segments, _ = self.model.transcribe(
            samples, language="en", beam_size=1, vad_filter=False,
            condition_on_previous_text=False,
            initial_prompt="The voice assistant is called Jarvis.",
        )
        return " ".join(s.text.strip() for s in segments).strip()


def ask_ollama(question: str, history: list[dict], model: str) -> str:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history[-10:])
    messages.append({"role": "user", "content": question})
    request = urllib.request.Request(
        OLLAMA_API,
        data=json.dumps({
            "model": model, "messages": messages, "stream": False,
            "think": False, "options": {"num_predict": 180},
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as result:
            answer_json = json.load(result)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            f"Ollama returned HTTP {exc.code}: "
            + exc.read(250).decode("utf-8", errors="replace")
        ) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(
            "Cannot reach local Ollama. Launch Ollama and check 'ollama list'."
        ) from exc

    answer = str(answer_json.get("message", {}).get("content", "")).strip()
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S | re.I).strip()
    if not answer:
        answer = "I couldn't form a response this time. Please try again."
    history.extend([
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer},
    ])
    del history[:-24]
    return answer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local JARVIS wake-word voice assistant")
    parser.add_argument("--model", default=MODEL, help="Ollama model name")
    parser.add_argument("--whisper-model", default="base", help="Whisper model (default: base)")
    parser.add_argument("--threshold", type=int, default=500, help="Microphone RMS threshold")
    parser.add_argument("--test-voice", action="store_true", help="Test speech playback only")
    args = parser.parse_args(argv)
    if args.test_voice:
        return 0 if speak("Hello, sir. Jarvis is online.") else 1
    if args.threshold < 50:
        parser.error("--threshold must be at least 50")

    print("=" * 56)
    print("  JARVIS HANDS-FREE | local Whisper + Ollama + Windows TTS")
    print("=" * 56)
    print('Wake word: "Jarvis" or "Hey Jarvis"')
    print('After "Yes, sir?", speak your question and then pause.')
    print('To quit: say "Jarvis", then "stop listening", or press Ctrl+C.')
    print("Microphone ACTIVE while this program runs; local processing only.")
    print("Use headphones if the computer picks up its own speech.\n")

    try:
        print("Loading Whisper (first launch may download model files)...")
        recognizer = Recognizer(args.whisper_model)
        print("Whisper ready. Waiting for 'Jarvis'...\n")
        history: list[dict] = []
        while True:
            try:
                samples = record_phrase(threshold=args.threshold, wake=True)
                if samples is None:
                    continue
                wake_text = recognizer.transcribe(samples)
            except Exception as exc:
                print("[Microphone/Whisper error]", exc, file=sys.stderr)
                return 1
            if not wake_text:
                continue
            print("[Heard]", wake_text)
            if not WAKE_PATTERN.search(wake_text):
                continue

            print("JARVIS: Yes, sir?")
            speak("Yes, sir?")
            time.sleep(0.2)
            print("Listening for your question...")
            try:
                samples = record_phrase(threshold=args.threshold, wake=False)
                question = recognizer.transcribe(samples) if samples is not None else ""
            except Exception as exc:
                print("[Microphone/Whisper error]", exc, file=sys.stderr)
                return 1
            if not question:
                print("No question heard. Waiting for 'Jarvis' again.\n")
                continue
            print("YOU:", question)
            if EXIT_PATTERN.search(question):
                print("JARVIS: Going offline, sir.")
                speak("Going offline, sir.")
                break
            try:
                print("JARVIS is thinking...")
                answer = ask_ollama(question, history, args.model)
            except RuntimeError as exc:
                print("[Ollama error]", exc, file=sys.stderr)
                speak("My local AI engine is not responding, sir.")
                continue
            print("JARVIS:", answer)
            speak(answer)
            time.sleep(0.3)
            print("\nWaiting for 'Jarvis' again...\n")
    except KeyboardInterrupt:
        print("\nJARVIS offline. Microphone released.")
    except RuntimeError as exc:
        print("[Startup error]", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
