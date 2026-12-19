# LUX — Personal Windows AI Assistant

A real desktop assistant for Frannzi's laptop (Intel i5, 12 GB RAM, integrated
graphics). A glowing orb floats above your windows; say **"Hey Lux"** and LUX
greets you — *"Hello Frannzi, how can I help you?"* — then listens, thinks
locally with Ollama, speaks back, and can control the laptop.

Everything runs on your machine. The only optional cloud part is the online
AI provider, which stays off unless you add an API key.

## What it does

- **Floating orb** — always on top, draggable, remembers its position.
  Animated states: idle breathing, listening rings, thinking orbit,
  speaking pulse. Click = open panel, double-click = talk, right-click = menu.
- **Wake word** — "Hey Lux" / "Lux", always listening in the background with
  a tiny Vosk grammar model (~40 MB, very low CPU). Pauses while LUX talks so
  it never wakes itself.
- **Voice conversation** — microphone → faster-whisper (`base.en`, int8 CPU)
  → Ollama → Piper text-to-speech (Windows SAPI fallback). Interrupt speech
  by clicking the orb. After each reply LUX keeps listening for a follow-up
  until you go quiet or say "stop" / "goodbye".
- **Laptop control** — open/close apps (Start-menu discovery + fuzzy match),
  open folders/files/websites/Windows Settings pages, search files, type
  dictated text, press keys/shortcuts, click, scroll, volume (exact % via
  pycaw), brightness, screenshots, lock/sleep/shutdown/restart, battery and
  system info, install software via winget, and a fixed list of approved
  system commands. **Destructive actions always ask first** (delete →
  Recycle Bin, never permanent; shutdown, install, close app, empty bin…).
  The AI model can only request these same named actions — it never gets a
  raw shell.
- **Memory** — conversation history and remembered facts in SQLite
  (`%APPDATA%\LUX\lux.db`), carried across restarts and fed to the model.
  Say *"remember that …"*, *"what do you remember about me"*, *"forget …"*.
- **Intelligence** — local Ollama by default (`qwen2.5:3b`, ~1.9 GB, fast on
  this hardware; `llama3.2:3b` also good). Optional online provider: any
  OpenAI-compatible API, switchable in Settings. API keys live in Windows
  Credential Manager or the `LUX_API_KEY` environment variable — never in
  the config file or code.
- **Desktop behaviour** — system tray, start minimized to orb + tray,
  optional auto-start with Windows, single-instance lock, settings for
  microphone, voice engine/rate, wake word, Whisper size, AI provider/model
  and startup.

Laptop commands work **instantly and offline** (deterministic router); only
open-ended conversation needs the AI model.

## Quick start (from source)

Requirements: Windows 10/11, Python 3.11+.

```powershell
powershell -ExecutionPolicy Bypass -File setup_windows.ps1
.\.venv\Scripts\python.exe main.py
```

The setup script creates a venv, installs dependencies, downloads the voice
models (~130 MB), and pulls `qwen2.5:3b` if Ollama is installed
(get Ollama free from https://ollama.com). First voice use also downloads
the Whisper model once (~140 MB).

Then say **"Hey Lux"**. Or click the orb → **Talk**, or just type.

## Build the installable .exe

PyInstaller cannot cross-compile, so build on Windows:

```powershell
powershell -ExecutionPolicy Bypass -File build_windows.ps1
```

This produces `dist\LUX\LUX.exe`. If Inno Setup 6 (free,
https://jrsoftware.org/isdl.php) is installed, it also produces
`Output\LUX-Setup-1.0.0.exe` — a proper installer with Start-menu entry,
optional desktop shortcut, optional auto-start, and an uninstaller.
Your data in `%APPDATA%\LUX` (memory, settings, voice models) survives
uninstall/reinstall.

## Try saying

- "Hey Lux" → "Open Chrome" / "Open my downloads" / "Open Wi-Fi settings"
- "Set volume to 40" · "Mute" · "Brightness to 70"
- "Take a screenshot" · "Find my invoice" · "What's my battery level?"
- "Type Hello team, the meeting moves to 3pm" (types into the active app)
- "Press ctrl and s" · "Scroll down" · "Copy" · "Paste"
- "Remember that I prefer dark interfaces" · "What do you remember about me?"
- "Close Spotify" (asks first) · "Lock my laptop" · "Shut down" (asks first)
- Anything else goes to the AI: "Explain recursion simply", "Draft a reply…"

## Project layout

```
main.py                  entry point (PyInstaller target)
lux/
  app.py                 controller: orb/panel/tray/voice wiring, autostart
  orb.py                 floating animated orb widget
  panel.py               chat panel UI
  settings_ui.py         settings dialog
  wakeword.py            Vosk "Hey Lux" listener
  voice.py               mic capture (VAD), faster-whisper STT, Piper/SAPI TTS
  ai.py                  engine: intent router -> Ollama / online provider
  intents.py             deterministic laptop-command parser
  automation.py          controlled Windows actions (no raw shell)
  memory.py              SQLite history + facts
  config.py              settings + paths (%APPDATA%\LUX)
  models.py              one-time voice-model downloads
scripts/                 make_icon.py, download_models.py
setup_windows.ps1        one-time setup
build_windows.ps1        PyInstaller + Inno Setup build
installer.iss            Inno Setup script
lux.spec                 PyInstaller spec
tests/test_core.py       core logic tests (no GUI/mic/Windows needed)
```

## Performance notes (i5 / 12 GB / HDD)

- Wake word: grammar-restricted Vosk — negligible CPU.
- Whisper `base.en` int8: ~1–2 s per short command on an i5. Use `tiny.en`
  in Settings if you want it faster, `small.en` if you want it smarter.
- Ollama `qwen2.5:3b` with 4k context: ~2.5 GB RAM while answering, unloads
  when idle. Avoid 7B+ models on this machine.
- Orb animation drops to a slow cadence when idle; no background loops.
- Everything is lazy-loaded: the orb appears before any model loads.

## Troubleshooting

- **Wake word doesn't respond** — Settings → Download voice models, then
  restart LUX. Check the microphone in Settings, and Windows Settings →
  Privacy → Microphone → allow desktop apps.
- **"I can't reach Ollama"** — start Ollama, then `ollama pull qwen2.5:3b`.
  Laptop commands still work without it.
- **No voice output** — Settings → Test voice. Piper needs the downloaded
  models; Windows SAPI voice works with zero downloads.
- **App won't open by name** — use the exact Start-menu name; LUX searches
  Start-menu shortcuts, known apps and PATH with fuzzy matching.
- **Logs** — `%APPDATA%\LUX\lux.log`.

## Privacy & safety

- Voice, wake word, memory and (by default) AI all stay on the laptop.
- No telemetry. Online AI only if you configure a key.
- Destructive actions require confirmation; deletes go to the Recycle Bin.
- Approved system commands are a fixed allow-list, run without a shell.
