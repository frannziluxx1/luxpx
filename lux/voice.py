"""Microphone capture, speech-to-text (faster-whisper) and text-to-speech
(Piper, falling back to Windows SAPI). All heavy imports are lazy so the
app starts fast and still runs when voice extras are not installed.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from .config import Config

IS_WINDOWS = sys.platform == "win32"
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0


class VoiceError(Exception):
    """A friendly, speakable error."""


# --------------------------------------------------------------------------
# Microphone
# --------------------------------------------------------------------------
def list_microphones() -> list[tuple[int, str]]:
    try:
        import sounddevice as sd
    except ImportError:
        return []
    devices = []
    for index, device in enumerate(sd.query_devices()):
        if device.get("max_input_channels", 0) > 0:
            devices.append((index, device["name"]))
    return devices


def record_until_silence(config: Config, max_seconds: float = 20.0,
                         silence_seconds: float = 1.0,
                         wait_for_speech: float = 6.0):
    """Record 16 kHz mono audio until the user stops talking.

    Returns a float32 numpy array, or None if no speech was heard.
    Energy-based voice activity detection keeps this cheap on an i5.
    """
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError as exc:
        raise VoiceError(
            "Voice input needs sounddevice and numpy. "
            "Run: pip install -r requirements-voice.txt"
        ) from exc

    sample_rate = 16000
    block = int(sample_rate * 0.05)  # 50 ms blocks
    chunks: list = []
    speech_started = False
    silence_blocks = 0
    started = time.time()
    noise_floor = 0.004

    try:
        with sd.InputStream(samplerate=sample_rate, channels=1, dtype="float32",
                            blocksize=block, device=config.mic_device) as stream:
            while True:
                data, _ = stream.read(block)
                level = float(np.sqrt(np.mean(np.square(data))))
                elapsed = time.time() - started
                if not speech_started:
                    noise_floor = max(noise_floor, level * 0.9)
                    if level > max(0.012, noise_floor * 3):
                        speech_started = True
                        chunks.append(data.copy())
                    elif elapsed > wait_for_speech:
                        return None
                    continue
                chunks.append(data.copy())
                if level < max(0.008, noise_floor * 2):
                    silence_blocks += 1
                    if silence_blocks * 0.05 >= silence_seconds:
                        break
                else:
                    silence_blocks = 0
                if elapsed > max_seconds:
                    break
    except VoiceError:
        raise
    except Exception as exc:
        raise VoiceError(f"I couldn't access the microphone: {exc}") from exc

    if not chunks:
        return None
    return np.concatenate(chunks, axis=0).flatten()


# --------------------------------------------------------------------------
# Speech-to-text
# --------------------------------------------------------------------------
class SpeechToText:
    def __init__(self, config: Config):
        self.config = config
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is not None:
            return self._model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise VoiceError(
                "Speech recognition needs faster-whisper. "
                "Run: pip install -r requirements-voice.txt"
            ) from exc
        # int8 on CPU: fast and light on an i5. Model downloads once (~140 MB
        # for base.en) into the Hugging Face cache.
        self._model = WhisperModel(
            self.config.whisper_model, device="cpu", compute_type="int8"
        )
        return self._model

    def transcribe(self, audio) -> str:
        with self._lock:
            model = self._load()
            segments, _info = model.transcribe(
                audio, language="en", beam_size=1, vad_filter=True
            )
            return " ".join(segment.text.strip() for segment in segments).strip()


# --------------------------------------------------------------------------
# Text-to-speech
# --------------------------------------------------------------------------
def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " code block omitted. ", text, flags=re.DOTALL)
    text = re.sub(r"[*_`#>]", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^\s*[•\-]\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


class TextToSpeech:
    """Interruptible speech. Piper when available, else Windows SAPI."""

    def __init__(self, config: Config):
        self.config = config
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._stop_requested = threading.Event()

    @property
    def speaking(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def _use_piper(self) -> bool:
        if self.config.tts_engine == "sapi":
            return False
        exe = self.config.resolved_piper_exe()
        voice = self.config.resolved_piper_voice()
        if self.config.tts_engine == "piper":
            return True
        return exe.exists() and voice.exists()

    def speak(self, text: str) -> None:
        """Blocking; call from a worker thread. stop() interrupts it."""
        text = clean_for_speech(text)
        if not text:
            return
        self.stop()
        self._stop_requested.clear()
        if self._use_piper():
            self._speak_piper(text)
        elif IS_WINDOWS:
            self._speak_sapi(text)
        else:
            self._speak_espeak(text)

    def stop(self) -> None:
        self._stop_requested.set()
        with self._lock:
            process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.kill()
        if IS_WINDOWS:
            try:
                import winsound

                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass

    # ---- engines ---------------------------------------------------------
    def _run(self, argv: list[str], stdin_text: str | None = None) -> None:
        with self._lock:
            self._process = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE if stdin_text is not None else None,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_NO_WINDOW,
            )
            process = self._process
        try:
            process.communicate(
                input=stdin_text.encode("utf-8") if stdin_text else None,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            process.kill()
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None

    def _speak_piper(self, text: str) -> None:
        exe = self.config.resolved_piper_exe()
        voice = self.config.resolved_piper_voice()
        if not exe.exists() or not voice.exists():
            raise VoiceError(
                "Piper voice files are missing. Use Settings → Download voice "
                "models, or switch the voice engine to Windows SAPI."
            )
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            wav_path = Path(tmp.name)
        try:
            self._run([str(exe), "--model", str(voice),
                       "--output_file", str(wav_path)], stdin_text=text)
            if self._stop_requested.is_set() or not wav_path.exists():
                return
            if IS_WINDOWS:
                import winsound

                winsound.PlaySound(str(wav_path),
                                   winsound.SND_FILENAME | winsound.SND_ASYNC)
                # Poll so stop() can interrupt playback.
                import wave

                with wave.open(str(wav_path)) as wav:
                    duration = wav.getnframes() / float(wav.getframerate())
                deadline = time.time() + duration + 0.2
                while time.time() < deadline and not self._stop_requested.is_set():
                    time.sleep(0.05)
            else:
                player = "aplay" if sys.platform.startswith("linux") else "afplay"
                self._run([player, str(wav_path)])
        finally:
            wav_path.unlink(missing_ok=True)

    def _speak_sapi(self, text: str) -> None:
        rate = max(-10, min(10, self.config.voice_rate))
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {rate}; "
            "$s.Speak([Console]::In.ReadToEnd())"
        )
        self._run(
            ["powershell", "-NoProfile", "-Command", script], stdin_text=text
        )

    def _speak_espeak(self, text: str) -> None:
        self._run(["espeak", text])
