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
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+|www\.\S+", "link", text)
    text = re.sub(r"[*_`#>]", "", text)
    text = re.sub(r"^\s*[•\-]\s*", "", text, flags=re.MULTILINE)
    # Drop emoji / pictographs Piper cannot pronounce.
    text = re.sub(
        r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text
    )
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def split_for_speech(text: str, max_chars: int = 280) -> list[str]:
    """Split a reply into sentence-sized chunks for TTS.

    AI replies can be far longer than the greeting. Synthesising and
    playing them chunk by chunk keeps Piper reliable on long text,
    starts speaking sooner, and lets interruption land between chunks
    instead of after one huge utterance.
    """
    text = text.strip()
    if not text:
        return []
    sentences = re.findall(r"[^.!?…]+[.!?…]*\s*", text)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        # Hard-wrap any single sentence longer than the limit.
        while len(sentence) > max_chars:
            cut = sentence.rfind(" ", 0, max_chars)
            if cut <= 0:
                cut = max_chars
            piece, sentence = sentence[:cut].strip(), sentence[cut:].strip()
            if current:
                chunks.append(current)
                current = ""
            chunks.append(piece)
        if current and len(current) + 1 + len(sentence) > max_chars:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


class TextToSpeech:
    """Interruptible speech. Piper when available, else Windows SAPI."""

    def __init__(self, config: Config):
        self.config = config
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()
        # Serialises utterances: a new speak() waits for the current one
        # to finish or be interrupted via stop(), never overlaps it.
        self._speak_lock = threading.Lock()
        self._stop_requested = threading.Event()
        self._speaking = False
        # Bumped by stop(); lets a queued utterance notice it was
        # interrupted before it started instead of speaking anyway.
        self._generation = 0

    @property
    def speaking(self) -> bool:
        # True for the whole utterance — Piper synthesis AND WAV playback.
        # (Checking only the synthesis process made interruption during
        # playback unreliable, because that process has already exited.)
        return self._speaking or (
            self._process is not None and self._process.poll() is None
        )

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
        chunks = split_for_speech(clean_for_speech(text))
        if not chunks:
            return
        generation = self._generation
        with self._speak_lock:
            if generation != self._generation:
                return  # interrupted while queued behind another utterance
            self._stop_requested.clear()
            self._speaking = True
            try:
                for chunk in chunks:
                    if (self._stop_requested.is_set()
                            or generation != self._generation):
                        break
                    if self._use_piper():
                        self._speak_piper(chunk)
                    elif IS_WINDOWS:
                        self._speak_sapi(chunk)
                    else:
                        self._speak_espeak(chunk)
            finally:
                self._speaking = False

    def stop(self) -> None:
        self._generation += 1
        self._stop_requested.set()
        self._speaking = False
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
                stderr=subprocess.PIPE,
                creationflags=_NO_WINDOW,
            )
            process = self._process
        try:
            _stdout, stderr = process.communicate(
                input=stdin_text.encode("utf-8") if stdin_text else None,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise VoiceError(f"{Path(argv[0]).name} timed out while speaking.")
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None
        # Surface synthesis failures instead of failing silently — a
        # Piper error on an AI reply must be visible, not just unheard.
        # (A non-zero exit caused by stop() killing the process is fine.)
        if process.returncode not in (0, None) and not self._stop_requested.is_set():
            detail = (stderr or b"").decode("utf-8", "replace").strip()
            tail = detail.splitlines()[-1] if detail else f"exit code {process.returncode}"
            raise VoiceError(f"{Path(argv[0]).name} failed: {tail}")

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
            if self._stop_requested.is_set():
                return
            if not wav_path.exists() or wav_path.stat().st_size <= 44:
                raise VoiceError(
                    "Piper produced no audio for that reply. "
                    "Check the voice model in Settings."
                )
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
