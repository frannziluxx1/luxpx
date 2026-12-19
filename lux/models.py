"""One-time downloads for the voice models (Vosk wake word + Piper TTS).

Whisper downloads itself on first use via faster-whisper. Ollama models are
pulled with `ollama pull` (see README / setup script).
"""
from __future__ import annotations

import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from .config import models_dir

VOSK_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
PIPER_WINDOWS_URL = (
    "https://github.com/rhasspy/piper/releases/download/"
    "2023.11.14-2/piper_windows_amd64.zip"
)
PIPER_VOICE_BASE = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
    "en/en_US/lessac/medium/en_US-lessac-medium.onnx"
)

ProgressCallback = Callable[[str], None]


def _download(url: str, destination: Path, progress: ProgressCallback) -> None:
    progress(f"Downloading {destination.name}…")
    request = urllib.request.Request(url, headers={"User-Agent": "LUX/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response, \
            open(destination, "wb") as out:
        shutil.copyfileobj(response, out, length=1024 * 256)


def voice_models_ready() -> bool:
    folder = models_dir()
    return (folder / "vosk-model-small-en-us-0.15").exists()


def download_voice_models(progress: ProgressCallback = lambda _m: None) -> str:
    folder = models_dir()
    done = []

    vosk_dir = folder / "vosk-model-small-en-us-0.15"
    if not vosk_dir.exists():
        archive = folder / "vosk.zip"
        _download(VOSK_URL, archive, progress)
        progress("Extracting wake-word model…")
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(folder)
        archive.unlink(missing_ok=True)
        done.append("wake-word model")

    if sys.platform == "win32":
        piper_dir = folder / "piper"
        if not (piper_dir / "piper.exe").exists():
            archive = folder / "piper.zip"
            _download(PIPER_WINDOWS_URL, archive, progress)
            progress("Extracting Piper voice engine…")
            with zipfile.ZipFile(archive) as zf:
                zf.extractall(folder)  # archive contains a piper/ folder
            archive.unlink(missing_ok=True)
            done.append("Piper engine")
        voice = folder / "en_US-lessac-medium.onnx"
        if not voice.exists():
            _download(PIPER_VOICE_BASE, voice, progress)
            _download(PIPER_VOICE_BASE + ".json",
                      folder / "en_US-lessac-medium.onnx.json", progress)
            done.append("Piper voice")

    if done:
        return "Downloaded: " + ", ".join(done) + ". Restart LUX to enable the wake word."
    return "Voice models are already downloaded."
