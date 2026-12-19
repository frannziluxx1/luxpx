"""Always-on wake-word detection: "Hey Lux" / "Lux".

Uses Vosk with a tiny grammar restricted to the wake phrases. That is the
lightweight way to get a custom wake phrase without training a model or
paying for a Porcupine key: the small English model is ~40 MB and the
grammar recogniser uses very little CPU on an i5.

The controller pauses this listener while LUX is recording a command or
speaking, so the microphone is never contended and LUX cannot wake itself.
"""
from __future__ import annotations

import json
import queue
import threading
import time
from typing import Callable

from .config import Config


class WakeWordListener:
    def __init__(self, config: Config, on_wake: Callable[[], None],
                 on_error: Callable[[str], None] | None = None):
        self.config = config
        self.on_wake = on_wake
        self.on_error = on_error or (lambda _msg: None)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self.running = False

    # ------------------------------------------------------------------
    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="lux-wakeword",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.running = False

    def pause(self) -> None:
        self._paused.set()

    def resume(self) -> None:
        self._paused.clear()

    # ------------------------------------------------------------------
    def _run(self) -> None:
        model_path = self.config.resolved_vosk_model()
        if not model_path.exists():
            self.on_error(
                "Wake word is off: the Vosk model is not downloaded yet. "
                "Open Settings and choose 'Download voice models'. "
                "Clicking the orb still works."
            )
            return
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except ImportError:
            self.on_error(
                "Wake word needs vosk and sounddevice. "
                "Run: pip install -r requirements-voice.txt"
            )
            return

        SetLogLevel(-1)
        try:
            model = Model(str(model_path))
        except Exception as exc:
            self.on_error(f"Wake-word model failed to load: {exc}")
            return

        phrases = [p.lower() for p in self.config.wake_phrases] or ["hey lux", "lux"]
        grammar = json.dumps(phrases + ["[unk]"])
        recognizer = KaldiRecognizer(model, 16000, grammar)
        audio_queue: queue.Queue[bytes] = queue.Queue(maxsize=50)
        last_wake = 0.0
        self.running = True

        def callback(indata, _frames, _time, _status):
            if self._paused.is_set():
                return
            try:
                audio_queue.put_nowait(bytes(indata))
            except queue.Full:
                pass

        try:
            with sd.RawInputStream(
                samplerate=16000, blocksize=4000, dtype="int16", channels=1,
                device=self.config.mic_device, callback=callback,
            ):
                while not self._stop.is_set():
                    try:
                        data = audio_queue.get(timeout=0.25)
                    except queue.Empty:
                        continue
                    if self._paused.is_set():
                        recognizer.Reset()
                        continue
                    heard = ""
                    if recognizer.AcceptWaveform(data):
                        heard = json.loads(recognizer.Result()).get("text", "")
                    else:
                        heard = json.loads(recognizer.PartialResult()).get("partial", "")
                    heard = heard.strip().lower()
                    if heard in phrases and time.time() - last_wake > 3.0:
                        last_wake = time.time()
                        recognizer.Reset()
                        self.on_wake()
        except Exception as exc:
            self.on_error(f"Wake-word listener stopped: {exc}")
        finally:
            self.running = False
