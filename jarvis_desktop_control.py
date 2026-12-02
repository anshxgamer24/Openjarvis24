"""JARVIS Hands-Free Plus for Windows.

Wake word -> Windows speech -> allowlisted browser/app/desktop actions or local Ollama.
This is a standalone script. It does NOT modify the OpenJarvis installation.

Requires: faster-whisper, sounddevice, numpy (in an independent Python venv).
Requires: Windows PowerShell/System.Speech for text-to-speech.
Optional: Ollama running locally with qwen3.5:4b for general questions.

Voice examples:
  "Jarvis" -> "Yes, sir?" -> "Open Chrome" -> "YouTube"
  "Jarvis, open YouTube"
  "Jarvis, open VS Code"
  "Jarvis, search Google for Python tutorials"
  "Jarvis, search YouTube for operating systems"
  "Jarvis, take a note buy pens tomorrow"
  "Jarvis, what's my computer status?"
  "Jarvis, what is machine learning?"
  "Jarvis, stop listening"

No arbitrary program execution, shell commands, or model-generated actions.
Some actions require a second voice confirmation because speech recognition can mishear commands.
Optional face greeting: --face-enroll once, then webcam check at startup.
Face matching is NOT reliable security authentication; photos may fool it.
"""

from __future__ import annotations

import argparse
import base64
from collections import deque
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus
from urllib.request import Request, urlopen
import webbrowser


MODEL_NAME = os.environ.get('JARVIS_OLLAMA_MODEL', 'qwen3.5:4b')
WHISPER_MODEL = os.environ.get('JARVIS_WHISPER_MODEL', 'base.en')
SAMPLE_RATE = 16000
BLOCK_SIZE = 1600  # 100 ms
SILENCE_SECONDS = 1.1
MAX_SPEECH_SECONDS = 12
START_TIMEOUT_SECONDS = 15
MIC_THRESHOLD = float(os.environ.get('JARVIS_MIC_THRESHOLD', '0.009'))
OLLAMA_CHAT_URL = 'http://127.0.0.1:11434/api/chat'
PREFERRED_BROWSER: str | None = None
NOTES_FILE = Path.home() / 'Documents' / 'JarvisNotes.txt'

SITES = {
    'youtube': 'https://www.youtube.com/',
    'yt': 'https://www.youtube.com/',
    'google': 'https://www.google.com/',
    'gmail': 'https://mail.google.com/',
    'chatgpt': 'https://chatgpt.com/',
    'github': 'https://github.com/',
    'wikipedia': 'https://www.wikipedia.org/',
    'google maps': 'https://maps.google.com/',
    'maps': 'https://maps.google.com/',
    'spotify': 'https://open.spotify.com/',
    'reddit': 'https://www.reddit.com/',
    'stack overflow': 'https://stackoverflow.com/',
}

FOLDERS = {
    'downloads': Path.home() / 'Downloads',
    'documents': Path.home() / 'Documents',
    'desktop': Path.home() / 'Desktop',
    'pictures': Path.home() / 'Pictures',
    'music': Path.home() / 'Music',
}

# Treat common spellings of the *name* as the wake word, but not broad
# sound-alikes such as "service" or "Travis" (which cause false activations).
WAKE_PATTERN = re.compile(
    r'\b(?:(?:hey|hi|hello)\s+)?(?:jarvis|jarviss|jarves|jarvice|jervis|jarviz|jarvas|jarvus|jar\s+vis)\b',
    re.IGNORECASE,
)
WHISPER_HINT = (
    'Jarvis. Hey Jarvis. Jarvis, open YouTube. Jarvis, open Chrome. '
    'Jarvis, search Google. Jarvis, open Visual Studio Code.'
)

# Whisper sometimes mishears "Jarvis" as "that was".
# Only treat this as a wake-word substitute at the START of an utterance.
MISHEARD_WAKE_PATTERN = re.compile(r'^that was(?:[\s,.:;!?-]+|$)', re.IGNORECASE)
SAFE_ALIAS_ACTIONS = {
    'chrome', 'edge', 'site', 'domain', 'app', 'folder', 'web_search',
    'youtube_search', 'time', 'date', 'status', 'note', 'read_notes', 'stop',
    'desktop', 'settings', 'task_manager', 'screenshot'
}


def extract_wake_command(phrase: str) -> tuple[bool, str]:
    """Match a real wake word, or a tightly scoped common STT mistake.

    Only allow a misheard wake word before a recognized, predefined action;
    no unrelated spoken conversation should trigger AI requests or programs.
    """
    match = WAKE_PATTERN.search(phrase)
    if match:
        return True, normalize((phrase[:match.start()] + ' ' + phrase[match.end():]).strip())
    alias = MISHEARD_WAKE_PATTERN.match(phrase)
    if alias:
        command = normalize(phrase[alias.end():])
        if not command or interpret(command).kind in SAFE_ALIAS_ACTIONS:
            print('[Wake word may have been misheard as "that was".]', flush=True)
            return True, command
    return False, ''
DOMAIN_PATTERN = re.compile(r'^(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s]*)?$', re.IGNORECASE)


@dataclass(frozen=True)
class Action:
    kind: str
    value: str = ''


def normalize(text: str) -> str:
    return re.sub(r'\s+', ' ', text.strip()).strip(' .?!,')


def interpret(text: str) -> Action:
    """Only this deterministic parser can authorize actions on the computer."""
    text = normalize(text)
    lower = text.lower()

    if not lower:
        return Action('empty')
    if re.search(r'\b(stop listening|go to sleep|quit jarvis|exit jarvis|goodbye jarvis)\b', lower):
        return Action('stop')
    if lower in {'cancel', 'never mind', 'nevermind'}:
        return Action('cancel')

    if lower in {'time', 'what time is it', 'tell me the time', 'current time'}:
        return Action('time')
    if lower in {'date', 'what is the date', 'what day is it', 'tell me the date'}:
        return Action('date')
    if any(phrase in lower for phrase in ('computer status', 'laptop status', 'disk space')):
        return Action('status')

    if lower in {'read my notes', 'read notes'}:
        return Action('read_notes')
    match = re.match(r'^(?:take a note|make a note|write a note|note)(?:\s+that)?(?:\s+(.+))?$', text, re.I)
    if match:
        return Action('note', match.group(1) or '')

    match = re.match(r'^(?:search (?:on )?youtube for|search youtube for|youtube search(?: for)?|find (.+) on youtube)\s*(.*)$', text, re.I)
    if match:
        query = match.group(1) or match.group(2)
        if query:
            return Action('youtube_search', query)
    match = re.match(r'^(?:search (?:on )?google for|search google for|google search(?: for)?|search for|look up)\s+(.+)$', text, re.I)
    if match:
        return Action('web_search', match.group(1))

    # Recognize short replies to "Chrome is open. Which site?".
    noun = re.sub(r'^(?:please\s+)?(?:open|launch|start|go to|visit|show me)\s+', '', lower).strip()
    noun = re.sub(r'\s+(?:website|site|app|application|browser)$', '', noun).strip()
    if noun in {'chrome', 'google chrome'}:
        return Action('chrome')
    if noun in {'edge', 'microsoft edge'}:
        return Action('edge')
    if noun in SITES:
        return Action('site', noun)
    if noun in {'notepad', 'calculator', 'calc', 'file explorer', 'explorer', 'paint', 'vs code', 'visual studio code', 'code'}:
        return Action('app', noun)
    if noun in FOLDERS:
        return Action('folder', noun)
    if noun in {'music', 'play music'}:
        return Action('site', 'spotify')
    if DOMAIN_PATTERN.fullmatch(noun):
        return Action('domain', noun)

    # Desktop actions are explicit, hard-coded voice commands, never generated
    # by the language model. Commands that may lose data require confirmation.
    if lower in {'open settings', 'open windows settings', 'windows settings', 'launch settings'}:
        return Action('settings')
    if lower in {'open task manager', 'launch task manager', 'show task manager'}:
        return Action('task_manager')
    if lower in {'take a screenshot', 'take screenshot', 'screenshot', 'capture screen'}:
        return Action('screenshot')

    desktop_commands = {
        'switch window': 'alt+tab', 'switch windows': 'alt+tab',
        'next window': 'alt+tab',
        'show desktop': 'win+d', 'hide windows': 'win+d',
        'minimize window': 'win+down', 'maximize window': 'win+up',
        'new tab': 'ctrl+t', 'open new tab': 'ctrl+t',
        'refresh page': 'ctrl+r', 'reload page': 'ctrl+r',
        'go back': 'alt+left', 'go forward': 'alt+right',
        'scroll down': 'scroll_down', 'scroll up': 'scroll_up',
        'page down': 'pagedown', 'page up': 'pageup',
        'volume up': 'volumeup', 'increase volume': 'volumeup',
        'volume down': 'volumedown', 'decrease volume': 'volumedown',
        'mute': 'volumemute', 'mute volume': 'volumemute',
        'unmute': 'volumemute', 'unmute volume': 'volumemute',
        'pause music': 'playpause', 'play music': 'playpause',
        'pause video': 'playpause', 'play video': 'playpause',
        'play pause': 'playpause', 'resume music': 'playpause',
        'next song': 'nexttrack', 'next track': 'nexttrack',
        'previous song': 'prevtrack', 'previous track': 'prevtrack',
        'press escape': 'esc', 'escape': 'esc',
    }
    if lower in desktop_commands:
        return Action('desktop', desktop_commands[lower])
    if lower in {'close tab', 'close this tab'}:
        return Action('close_tab')
    if lower in {'close window', 'close this window'}:
        return Action('close_window')
    match = re.fullmatch(r'(?:type|write)\s+(.{1,240})', text, re.I)
    if match:
        return Action('type_text', match.group(1))
    if lower in {'paste', 'paste clipboard'}:
        return Action('paste_clipboard')

    if re.match(r'^(?:open|launch|start|go to|visit|show me)\s+', lower):
        return Action('unsupported', noun)

    return Action('chat', text)


def windows_speak(text: str) -> None:
    """Speak via Windows System.Speech; Base64 transport prevents PS injection."""
    text = text.strip()
    if not text:
        return
    print(f'JARVIS: {text}', flush=True)
    encoded = base64.b64encode(text.encode('utf-16-le')).decode('ascii')
    ps = (
        'Add-Type -AssemblyName System.Speech; '
        f"$t=[Text.Encoding]::Unicode.GetString([Convert]::FromBase64String('{encoded}')); "
        '$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; '
        '$s.Speak($t); $s.Dispose()'
    )
    try:
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', ps],
            check=True, timeout=75, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, creationflags=flags,
        )
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
        print(f'[Windows speech unavailable: {exc}]', file=sys.stderr)


def chrome_executable() -> str | None:
    candidates = [
        Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'Google/Chrome/Application/chrome.exe',
        Path(os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)')) / 'Google/Chrome/Application/chrome.exe',
        Path(os.environ.get('LOCALAPPDATA', '')) / 'Google/Chrome/Application/chrome.exe',
    ]
    binary = shutil.which('chrome.exe') or shutil.which('chrome')
    if binary:
        return binary
    try:
        import winreg  # type: ignore[import-not-found]
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe') as key:
                    path, _ = winreg.QueryValueEx(key, '')
                    if Path(path).is_file():
                        return path
            except OSError:
                continue
    except ImportError:
        pass
    for path in candidates:
        if path.is_file():
            return str(path)
    return None



def edge_executable() -> str | None:
    """Find the installed Windows Edge executable; it is often not on PATH."""
    candidates = [
        Path(os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)')) / 'Microsoft/Edge/Application/msedge.exe',
        Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'Microsoft/Edge/Application/msedge.exe',
        Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft/Edge/Application/msedge.exe',
    ]
    # App Paths entries may point to a nonstandard installation directory.
    try:
        import winreg  # type: ignore[import-not-found]
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe') as key:
                    path, _ = winreg.QueryValueEx(key, '')
                    if Path(path).is_file():
                        return path
            except OSError:
                continue
    except ImportError:
        pass
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return shutil.which('msedge.exe')


def launch_edge(url: str | None = None) -> bool:
    """Open Microsoft Edge using its installed path or Windows URI handler."""
    executable = edge_executable()
    if executable:
        args = [executable, '--new-window', url or 'about:blank']
        try:
            subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            pass
    # Windows also registers the microsoft-edge: URI scheme. URL is only
    # supplied by the script's allowlisted site/search/domain actions.
    try:
        os.startfile('microsoft-edge:' + (url or 'https://www.bing.com/'))  # type: ignore[attr-defined]
        return True
    except (OSError, AttributeError):
        return False


def vscode_executable() -> str | None:
    found = shutil.which('code.cmd') or shutil.which('code.exe')
    if found:
        return found
    for path in (
        Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs/Microsoft VS Code/Code.exe',
        Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'Microsoft VS Code/Code.exe',
    ):
        if path.is_file():
            return str(path)
    return None


def open_app(app: str) -> str:
    commands = {
        'notepad': 'notepad.exe',
        'calculator': 'calc.exe',
        'calc': 'calc.exe',
        'file explorer': 'explorer.exe',
        'explorer': 'explorer.exe',
        'paint': 'mspaint.exe',
    }
    try:
        if app in {'vs code', 'visual studio code', 'code'}:
            exe = vscode_executable()
            if not exe:
                return 'I could not find Visual Studio Code on this PC.'
            if exe.lower().endswith('.cmd'):
                # Launching the trusted installed VS Code shim only; no user shell input.
                os.startfile(exe)  # type: ignore[attr-defined]
            else:
                subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return 'Opening Visual Studio Code.'
        subprocess.Popen([commands[app]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f'Opening {app}.'
    except (OSError, KeyError) as exc:
        return f'I could not open {app}: {exc}'


def browser_open(url: str) -> str:
    """Prefer the browser that the user explicitly opened earlier."""
    try:
        if PREFERRED_BROWSER == 'chrome':
            exe = chrome_executable()
            if exe:
                subprocess.Popen([exe, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return 'Opened the website.'
        if PREFERRED_BROWSER == 'edge':
            return ('Opened the website.' if launch_edge(url)
                    else 'I could not launch Microsoft Edge. Check whether Edge is installed.')
        ok = webbrowser.open_new_tab(url)
        return 'Opened the website.' if ok else 'I asked Windows to open the site, but could not verify the browser opened.'
    except Exception as exc:
        return f'I could not open the website: {exc}'


def open_chrome() -> str:
    global PREFERRED_BROWSER
    exe = chrome_executable()
    if exe:
        try:
            subprocess.Popen([exe, '--new-window', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            PREFERRED_BROWSER = 'chrome'
            return 'Chrome is open. Which website would you like?'
        except OSError:
            pass
    PREFERRED_BROWSER = None
    browser_open('https://www.google.com/')
    return 'I could not find Chrome, so I tried your default browser. Which website would you like?'


def ask_ollama(question: str, history: list[dict[str, str]]) -> str:
    system = (
        'You are JARVIS, a helpful local voice assistant. Respond concisely (1 to 3 short sentences). '
        'You cannot execute computer actions yourself; they are handled by separate approved commands. '
        'Never claim you launched programs or changed the PC when you did not.'
    )
    messages = [{'role': 'system', 'content': system}] + history[-12:] + [{'role': 'user', 'content': question}]
    payload = json.dumps({
        'model': MODEL_NAME, 'messages': messages, 'stream': False,
        'think': False, 'options': {'num_predict': 180, 'temperature': 0.5},
    }).encode('utf-8')
    request = Request(OLLAMA_CHAT_URL, data=payload, headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urlopen(request, timeout=120) as response:
            data = json.loads(response.read().decode('utf-8'))
        answer = (data.get('message') or {}).get('content', '').strip()
        if not answer:
            answer = 'The local model did not return an answer.'
        history.extend([{'role': 'user', 'content': question}, {'role': 'assistant', 'content': answer}])
        return answer[:900]
    except HTTPError as exc:
        if exc.code == 404:
            return f'I cannot find the Ollama model {MODEL_NAME}. Check ollama list.'
        return f'Ollama returned HTTP error {exc.code}.'
    except (URLError, TimeoutError, OSError):
        return 'I cannot reach Ollama. Please start Ollama and try again.'
    except (ValueError, KeyError):
        return 'I received an unexpected reply from Ollama.'


# Voice is easy to misrecognize. Never authorize destructive, transactional,
# administrative, or arbitrary shell operations from the model or a misheard phrase.
CONFIRM_KINDS = {'close_tab', 'close_window', 'type_text', 'paste_clipboard'}


def desktop_action(action: Action) -> str:
    """Apply predefined local keyboard and UI commands via PyAutoGUI."""
    try:
        import pyautogui as pg
    except ImportError:
        return ('Desktop control needs PyAutoGUI. Install it in your '
                'jarvis-handsfree-env to enable these commands.')
    pg.FAILSAFE = True  # mouse at upper-left interrupts unsafe automation
    pg.PAUSE = 0.09
    kind, value = action.kind, action.value
    try:
        if kind == 'desktop':
            if value == 'scroll_down':
                pg.scroll(-5)
            elif value == 'scroll_up':
                pg.scroll(5)
            elif '+' in value:
                pg.hotkey(*value.split('+'))
            else:
                pg.press(value)
            return 'Done.'
        if kind == 'close_tab':
            pg.hotkey('ctrl', 'w')
            return 'Closed the current tab.'
        if kind == 'close_window':
            pg.hotkey('alt', 'f4')
            return 'Sent close to the active window.'
        if kind == 'paste_clipboard':
            pg.hotkey('ctrl', 'v')
            return 'Pasted into the active window.'
        if kind == 'type_text':
            if not value.isascii() or not value.isprintable():
                return 'Typing currently supports single-line English text only.'
            pg.write(value, interval=0.018)
            return 'Typed the text without pressing Enter.'
    except pg.FailSafeException:
        return 'Stopped because the mouse reached the screen corner.'
    except Exception as exc:
        return f'Desktop action failed: {exc}'
    return 'Unsupported desktop action.'


def run_action_with_confirmation(action: Action, history: list[dict[str, str]],
                                 model, sd, np) -> tuple[bool, bool]:
    """Sensitive desktop actions require a second, exact spoken confirmation."""
    if action.kind in CONFIRM_KINDS:
        prompts = {
            'type_text': 'Type your dictated text into the active window?',
            'paste_clipboard': 'Paste the clipboard into the active window?',
            'close_tab': 'Close the current tab? Unsaved work might be lost.',
            'close_window': 'Close the active window? Unsaved work might be lost.',
        }
        windows_speak(prompts[action.kind] + ' Say confirm or cancel.')
        time.sleep(0.4)
        heard = normalize(listen(model, sd, np, timeout=9)).lower()
        if heard not in {'confirm', 'yes confirm', 'confirm please'}:
            windows_speak('Cancelled.')
            return False, False
        # A short delay gives the user time to focus the target window.
        windows_speak('Confirmed. Executing in two seconds.')
        time.sleep(2)
    return perform(action, history, confirmed=True)


def perform(action: Action, history: list[dict[str, str]], confirmed: bool = False) -> tuple[bool, bool]:
    """Execute approved action. Returns (exit_requested, expect_website_followup)."""
    kind, value = action.kind, action.value
    if kind in CONFIRM_KINDS and not confirmed:
        windows_speak('This action needs your spoken confirmation first.')
        return False, False
    if kind == 'desktop' or kind in CONFIRM_KINDS:
        windows_speak(desktop_action(action))
        return False, False
    if kind == 'settings':
        try:
            os.startfile('ms-settings:')  # type: ignore[attr-defined]
            windows_speak('Opening Windows Settings.')
        except OSError:
            windows_speak('I could not open Settings.')
        return False, False
    if kind == 'task_manager':
        try:
            subprocess.Popen(['taskmgr.exe'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            windows_speak('Opening Task Manager.')
        except OSError:
            windows_speak('I could not open Task Manager.')
        return False, False
    if kind == 'screenshot':
        try:
            import pyautogui as pg
            target_dir = Path.home() / 'Pictures' / 'JarvisScreenshots'
            target_dir.mkdir(parents=True, exist_ok=True)
            path = target_dir / ('screenshot_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.png')
            pg.screenshot().save(path)
            windows_speak('Screenshot saved locally in Pictures, JarvisScreenshots.')
        except ImportError:
            windows_speak('Install PyAutoGUI to enable screenshots.')
        except Exception as exc:
            windows_speak('I could not save the screenshot.')
            print('[Screenshot error]', exc)
        return False, False
    if kind == 'stop':
        windows_speak('Going offline. Goodbye.')
        return True, False
    if kind in {'empty', 'cancel'}:
        if kind == 'cancel':
            windows_speak('Cancelled.')
        return False, False
    if kind == 'chrome':
        windows_speak(open_chrome())
        return False, True
    if kind == 'edge':
        global PREFERRED_BROWSER
        if launch_edge():
            PREFERRED_BROWSER = 'edge'
            windows_speak('Opening Microsoft Edge. Which website would you like?')
            return False, True
        windows_speak('I could not launch Microsoft Edge. Please check whether it is installed.')
        return False, False
    if kind == 'site':
        result = browser_open(SITES[value])
        windows_speak(f'Opening {value}. ' + ('' if result.startswith('Opened') else result))
        return False, False
    if kind == 'domain':
        result = browser_open('https://' + value)
        windows_speak(f'Opening {value}. ' + ('' if result.startswith('Opened') else result))
        return False, False
    if kind == 'web_search':
        browser_open('https://www.google.com/search?q=' + quote_plus(value))
        windows_speak('Searching Google for ' + value[:100])
        return False, False
    if kind == 'youtube_search':
        browser_open('https://www.youtube.com/results?search_query=' + quote_plus(value))
        windows_speak('Searching YouTube for ' + value[:100])
        return False, False
    if kind == 'app':
        windows_speak(open_app(value))
        return False, False
    if kind == 'folder':
        try:
            folder = FOLDERS[value]
            if not folder.is_dir():
                windows_speak(f'I could not find your {value} folder.')
            else:
                os.startfile(str(folder))  # type: ignore[attr-defined]
                windows_speak(f'Opening {value}.')
        except OSError:
            windows_speak(f'I could not open {value}.')
        return False, False
    if kind == 'time':
        windows_speak('It is ' + datetime.now().strftime('%I:%M %p').lstrip('0') + '.')
        return False, False
    if kind == 'date':
        windows_speak('Today is ' + datetime.now().strftime('%A, %B %d, %Y') + '.')
        return False, False
    if kind == 'status':
        disk = Path.home().anchor or 'C:\\'
        try:
            usage = shutil.disk_usage(disk)
            free = round(usage.free / (1024 ** 3))
            windows_speak(f'Your computer runs {platform.system()}. About {free} gigabytes of space are free on the system drive.')
        except OSError:
            windows_speak(f'Your computer runs {platform.system()}, but I could not read disk space.')
        return False, False
    if kind == 'note':
        if not value:
            windows_speak('Say the note after Jarvis, take a note.')
        else:
            try:
                NOTES_FILE.parent.mkdir(parents=True, exist_ok=True)
                with NOTES_FILE.open('a', encoding='utf-8') as f:
                    f.write(datetime.now().strftime('%Y-%m-%d %H:%M') + ' — ' + value[:500] + '\n')
                windows_speak('Saved your note in Documents, JarvisNotes.txt.')
            except OSError:
                windows_speak('I could not save the note.')
        return False, False
    if kind == 'read_notes':
        try:
            if not NOTES_FILE.exists():
                windows_speak('You do not have any saved notes yet.')
            else:
                lines = NOTES_FILE.read_text(encoding='utf-8').splitlines()
                windows_speak('Your latest note: ' + lines[-1][-380:] if lines else 'You do not have any notes yet.')
        except OSError:
            windows_speak('I could not read the notes file.')
        return False, False
    if kind == 'unsupported':
        windows_speak('I cannot open that application yet. I can open Chrome, Edge, VS Code, Notepad, Calculator, Paint, File Explorer, folders and common websites.')
        return False, False
    if kind == 'chat':
        windows_speak(ask_ollama(value, history))
        return False, False
    windows_speak('I did not understand that request.')
    return False, False


def record_utterance(sd, np, timeout: int = START_TIMEOUT_SECONDS):
    """Listen until initial sound and then ~0.85s of silence, bounded at 12s."""
    pre = deque(maxlen=7)  # retain 0.7 s before the detected speech onset
    frames = []
    activated = False
    silence = 0.0
    started_at = time.monotonic()
    total_speech = 0.0
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype='float32', blocksize=BLOCK_SIZE) as stream:
        while True:
            samples, overflowed = stream.read(BLOCK_SIZE)
            if overflowed:
                print('[Audio overflow: system may be busy]')
            wave = np.asarray(samples[:, 0], dtype='float32')
            loud = float(np.sqrt(np.mean(wave * wave))) > MIC_THRESHOLD
            if not activated:
                pre.append(wave.copy())
                if loud:
                    activated = True
                    frames.extend(pre)
                    pre.clear()
                elif time.monotonic() - started_at > timeout:
                    return None
            else:
                frames.append(wave.copy())
                total_speech += BLOCK_SIZE / SAMPLE_RATE
                silence = 0 if loud else silence + BLOCK_SIZE / SAMPLE_RATE
                if (silence >= SILENCE_SECONDS and total_speech >= 0.35) or total_speech >= MAX_SPEECH_SECONDS:
                    break
    return np.concatenate(frames) if frames else None


def listen(model, sd, np, timeout: int = START_TIMEOUT_SECONDS) -> str:
    audio = record_utterance(sd, np, timeout)
    if audio is None or len(audio) < SAMPLE_RATE * 0.3:
        return ''
    print('Transcribing...', flush=True)
    segments, _ = model.transcribe(
        audio, language='en', beam_size=5, temperature=0,
        initial_prompt=WHISPER_HINT, vad_filter=False,
        condition_on_previous_text=False,
    )
    phrase = normalize(' '.join(s.text for s in segments))
    if phrase:
        print('You:', phrase, flush=True)
    return phrase


def self_test() -> int:
    tests = {
        'Open Chrome': Action('chrome'),
        'open youtube': Action('site', 'youtube'),
        'YouTube': Action('site', 'youtube'),
        'open Google Chrome': Action('chrome'),
        'open microsoft edge': Action('edge'),
        'open Edge browser': Action('edge'),
        'open microsoft edge browser': Action('edge'),
        'Open VS Code': Action('app', 'vs code'),
        'search for Python for beginners': Action('web_search', 'Python for beginners'),
        'search YouTube for Python tutorials': Action('youtube_search', 'Python tutorials'),
        'open calculator': Action('app', 'calculator'),
        'take a note finish homework': Action('note', 'finish homework'),
        'stop listening': Action('stop'),
        'how does AI work': Action('chat', 'how does AI work'),
        'open photoshop': Action('unsupported', 'photoshop'),
        'open settings': Action('settings'),
        'open task manager': Action('task_manager'),
        'take screenshot': Action('screenshot'),
        'switch window': Action('desktop', 'alt+tab'),
        'maximize window': Action('desktop', 'win+up'),
        'volume down': Action('desktop', 'volumedown'),
        'mute': Action('desktop', 'volumemute'),
        'pause music': Action('desktop', 'playpause'),
        'new tab': Action('desktop', 'ctrl+t'),
        'scroll down': Action('desktop', 'scroll_down'),
        'close tab': Action('close_tab'),
        'type Hello world': Action('type_text', 'Hello world'),
        'paste': Action('paste_clipboard'),
    }
    for phrase, expected in tests.items():
        actual = interpret(phrase)
        if actual != expected:
            print('FAIL:', phrase, 'expected:', expected, 'actual:', actual)
            return 1
    wake_tests = {
        'Jarvis, open YouTube': (True, 'open YouTube'),
        'Hey Jarvis': (True, ''),
        'Hey Jervis': (True, ''),
        'Jarvice, open Chrome': (True, 'open Chrome'),
        'Jarvis, open Microsoft Edge': (True, 'open Microsoft Edge'),
        'jar vis': (True, ''),
        'Jarvus, open YouTube': (True, 'open YouTube'),
        'That was open YouTube': (True, 'open YouTube'),
        'That was': (True, ''),
        'That was a great movie': (False, ''),
        'open YouTube': (False, ''),  # don't act without a wake word
        'Service, open YouTube': (False, ''),  # avoid generic false activations
    }
    for phrase, expected in wake_tests.items():
        actual = extract_wake_command(phrase)
        if actual != expected:
            print('FAIL wake:', phrase, 'expected:', expected, 'actual:', actual)
            return 1
    print('All', len(tests), 'command parser checks and', len(wake_tests), 'wake tests passed.')
    return 0


# Optional, local, opt-in face recognition for greeting (NOT authentication).
# Only a compact OpenCV face model is saved; camera frames stay in memory.
FACE_DIR = Path.home() / '.jarvis-face'
FACE_MODEL_FILE = FACE_DIR / 'owner_face.yml'
FACE_MATCH_THRESHOLD = float(os.environ.get('JARVIS_FACE_DISTANCE', '68'))


def _face_setup():
    """Import the optional computer-vision modules only when face mode is used."""
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        print(f'[Face recognition unavailable: {exc}]')
        print('Install: uv pip install --python "%USERPROFILE%\\jarvis-handsfree-env\\Scripts\\python.exe" opencv-contrib-python')
        return None
    if not hasattr(cv2, 'face') or not hasattr(cv2.face, 'LBPHFaceRecognizer_create'):
        print('[This OpenCV installation lacks cv2.face; use opencv-contrib-python, not opencv-python.]')
        return None
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
    if detector.empty():
        print('[OpenCV face detector failed to load.]')
        return None
    return cv2, np, detector


def _camera_open(cv2, device: int):
    if platform.system() == 'Windows':
        camera = cv2.VideoCapture(device, cv2.CAP_DSHOW)
        if camera.isOpened():
            return camera
        camera.release()
    return cv2.VideoCapture(device)


def _faces_in_frame(cv2, detector, frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    regions = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(90, 90))
    return gray, regions


def _face_crop(cv2, gray, rect):
    x, y, w, h = [int(i) for i in rect]
    face = gray[y:y + h, x:x + w]
    face = cv2.resize(face, (160, 160), interpolation=cv2.INTER_AREA)
    return cv2.equalizeHist(face)


def enroll_owner_face(camera_index: int) -> int:
    """Enroll one consenting user; raw camera images are never written to disk."""
    setup = _face_setup()
    if setup is None:
        return 2
    cv2, np, detector = setup
    print('FACE ENROLLMENT: Only enroll your own face (or a person who agrees).')
    print('A local biometric template will be saved, but individual photos will not.')
    print('Camera opens now. Press SPACE to begin collecting samples. Press Q to cancel.')
    camera = _camera_open(cv2, camera_index)
    if not camera.isOpened():
        print('[Cannot open camera. Check Windows camera permissions and --camera number.]')
        return 2
    samples = []
    collecting = False
    last_sample = 0.0
    try:
        while True:
            ok, frame = camera.read()
            if not ok:
                print('[Unable to read a frame from the webcam.]')
                return 2
            frame = cv2.flip(frame, 1)
            gray, regions = _faces_in_frame(cv2, detector, frame)
            for x, y, w, h in regions:
                cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 200, 255), 2)
            if collecting and len(regions) == 1 and time.monotonic() - last_sample >= .13:
                samples.append(_face_crop(cv2, gray, regions[0]))
                last_sample = time.monotonic()
            msg = f'Capturing {len(samples)}/50; move head slightly' if collecting else 'SPACE: enroll | Q: cancel'
            cv2.putText(frame, msg, (12, 32), cv2.FONT_HERSHEY_SIMPLEX, .65, (255,255,255), 2)
            cv2.imshow('JARVIS face enrollment (local)', frame)
            if len(samples) >= 50:
                break
            key = cv2.waitKey(25) & 0xff
            if key in (ord('q'), 27):
                print('Enrollment canceled. No face model was changed.')
                return 1
            if key == 32:
                collecting = True
    finally:
        camera.release()
        cv2.destroyAllWindows()
    recognizer = cv2.face.LBPHFaceRecognizer_create()
    recognizer.train(samples, np.ones(len(samples), dtype=np.int32))
    FACE_DIR.mkdir(parents=True, exist_ok=True)
    temp = FACE_DIR / 'owner_face_tmp.yml'
    try:
        recognizer.write(str(temp))
        temp.replace(FACE_MODEL_FILE)
    except OSError as exc:
        print('[Could not save face template]', exc)
        return 2
    print('Face enrollment complete. Local template:', FACE_MODEL_FILE)
    print('NOTE: This is a convenience greeting, not secure identity verification.')
    return 0


def check_owner_face(camera_index: int, seconds: float = 12.0) -> bool:
    """Brief, local webcam check. Returns True for repeated close matches."""
    if not FACE_MODEL_FILE.is_file():
        print('[No enrolled face: use --face-enroll first.]')
        return False
    setup = _face_setup()
    if setup is None:
        return False
    cv2, np, detector = setup
    camera = _camera_open(cv2, camera_index)
    if not camera.isOpened():
        print('[Cannot open camera. Voice commands can still run.]')
        return False
    recognizer = cv2.face.LBPHFaceRecognizer_create()
    try:
        recognizer.read(str(FACE_MODEL_FILE))
    except Exception as exc:
        print('[Could not load enrolled face]', exc)
        camera.release()
        return False
    votes = deque(maxlen=7)
    matched = False
    deadline = time.monotonic() + seconds
    print('Face check: camera active for up to 12 seconds. Press Q to skip.')
    try:
        while time.monotonic() < deadline:
            ok, frame = camera.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)
            gray, regions = _faces_in_frame(cv2, detector, frame)
            text = 'Look at the camera'
            if len(regions) == 1:
                label, distance = recognizer.predict(_face_crop(cv2, gray, regions[0]))
                good = label == 1 and distance <= FACE_MATCH_THRESHOLD
                votes.append(good)
                text = f'Face score: {distance:.1f} (lower is closer)'
                x,y,w,h = [int(i) for i in regions[0]]
                cv2.rectangle(frame,(x,y),(x+w,y+h),(0,180,0) if good else (0,80,255),2)
                if len(votes) >= 5 and sum(votes) >= 5:
                    matched = True
                    text = 'Face recognized'
            else:
                votes.clear()
            cv2.putText(frame, text, (12,32), cv2.FONT_HERSHEY_SIMPLEX,.65,(255,255,255),2)
            cv2.imshow('JARVIS face check (Q to skip)', frame)
            if matched:
                cv2.waitKey(600)
                break
            if cv2.waitKey(25) & 0xff in (ord('q'),27):
                break
    finally:
        camera.release()
        cv2.destroyAllWindows()
    print('Face match:', 'yes' if matched else 'no (or skipped)')
    return matched


def delete_owner_face() -> int:
    if FACE_MODEL_FILE.exists():
        FACE_MODEL_FILE.unlink()
        print('Local enrolled face template deleted:', FACE_MODEL_FILE)
    else:
        print('No enrolled face template found.')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description='Local JARVIS voice assistant for Windows')
    parser.add_argument('--test-voice', action='store_true', help='Check Windows text to speech')
    parser.add_argument('--self-test', action='store_true', help='Check command parsing without microphone')
    parser.add_argument('--list-mics', action='store_true', help='Show audio devices')
    parser.add_argument('--diagnose-wake', action='store_true', help='Transcribe wake words without taking any action')
    parser.add_argument('--face-enroll', action='store_true', help='Enroll your face using webcam, locally')
    parser.add_argument('--face-test', action='store_true', help='Test your saved face profile (no voice commands)')
    parser.add_argument('--face-delete', action='store_true', help='Delete your saved face template')
    parser.add_argument('--no-face', action='store_true', help='Skip face greeting this session')
    parser.add_argument('--camera', type=int, default=0, help='Webcam device number (default: 0)')
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if platform.system() != 'Windows':
        print('This voice version requires Windows.')
        return 2
    if args.test_voice:
        windows_speak('Hello, sir. Jarvis is online.')
        return 0
    if args.face_enroll:
        return enroll_owner_face(args.camera)
    if args.face_delete:
        return delete_owner_face()
    if args.face_test:
        return 0 if check_owner_face(args.camera) else 1

    try:
        import sounddevice as sd
    except ImportError:
        print('Missing sounddevice. Install it into your jarvis-handsfree-env.')
        return 2
    if args.list_mics:
        print(sd.query_devices())
        return 0
    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError as exc:
        print(f'Missing package: {exc}. Install numpy and faster-whisper in your jarvis-handsfree-env.')
        return 2

    print('=' * 62)
    print('  JARVIS | Wake word + PC controls + Ollama + Windows TTS')
    print('=' * 62)
    print('Say "Jarvis" then a command, or "Jarvis, open YouTube".')
    print('Say "Jarvis, stop listening" or press Ctrl+C to quit.')
    print('Audio is processed locally; browser searches connect to websites.')
    print('Close, paste, and type commands require explicit voice confirmation.')
    print('No shell commands, automatic file deletion, payments, or account changes.')
    print('Loading Faster-Whisper model:', WHISPER_MODEL)
    print('First run may need to download the model.')
    try:
        model = WhisperModel(WHISPER_MODEL, device='cpu', compute_type='int8')
    except Exception as exc:
        print('Whisper model load failed:', exc)
        return 2
    if args.diagnose_wake:
        print('Wake-word test mode: say Jarvis, or Hey Jarvis. Nothing will open.')
        print('Press Ctrl+C to stop. This diagnostic saves no audio recordings.')
        try:
            while True:
                phrase = listen(model, sd, np)
                if phrase:
                    recognized, command = extract_wake_command(phrase)
                    print('Wake detected:', recognized, '| Remaining words:', repr(command), flush=True)
        except KeyboardInterrupt:
            print('\nWake-word test finished.')
        return 0
    history: list[dict[str, str]] = []
    if not args.no_face and FACE_MODEL_FILE.is_file():
        if check_owner_face(args.camera):
            windows_speak('Welcome back, sir. Face recognized.')
        else:
            print('[Face not recognized or skipped. Voice mode remains available.]')
    windows_speak('Jarvis is online.')
    time.sleep(0.35)
    print('Waiting for "Jarvis"...', flush=True)

    try:
        while True:
            phrase = listen(model, sd, np)
            if not phrase:
                continue
            woke, command = extract_wake_command(phrase)
            if not woke:
                print('[Wake word not detected; waiting for "Jarvis".]', flush=True)
                continue
            if not command:
                windows_speak('Yes, sir?')
                time.sleep(0.35)
                command = listen(model, sd, np, timeout=12)
                if not command:
                    print('No command heard. Returning to wake word.')
                    continue
            action = interpret(command)
            exit_requested, website_followup = run_action_with_confirmation(action, history, model, sd, np)
            if exit_requested:
                break
            if website_followup:
                time.sleep(0.35)
                followup = listen(model, sd, np, timeout=12)
                if followup:
                    if WAKE_PATTERN.search(followup):
                        followup = normalize(WAKE_PATTERN.sub('', followup))
                    if followup:
                        exit_requested, _ = run_action_with_confirmation(interpret(followup), history, model, sd, np)
                        if exit_requested:
                            break
            time.sleep(0.35)  # Let speaker output decay before listening.
            print('Waiting for "Jarvis"...', flush=True)
    except KeyboardInterrupt:
        print('\nStopped by Ctrl+C.')
    except Exception as exc:
        print('[Microphone or voice error]', exc)
        print('Try --list-mics or adjust JARVIS_MIC_THRESHOLD.')
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
