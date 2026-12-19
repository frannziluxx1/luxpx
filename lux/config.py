"""Configuration and filesystem paths for LUX.

Config lives in %APPDATA%\\LUX\\config.json on Windows. API keys are never
stored here: they come from an environment variable or the OS keyring.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path


def app_data_dir() -> Path:
    override = os.environ.get("LUX_HOME")
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        path = Path(os.environ.get("APPDATA", Path.home())) / "LUX"
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / "LUX"
    else:
        path = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "LUX"
    path.mkdir(parents=True, exist_ok=True)
    return path


def models_dir() -> Path:
    path = app_data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Config:
    user_name: str = "Frannzi"
    greeting: str = "Hello Frannzi, how can I help you?"

    # Intelligence: "ollama" (local) or "online" (OpenAI-compatible API)
    provider: str = "ollama"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"          # ~1.9 GB, fast on an i5 / 12 GB RAM
    online_base_url: str = "https://api.openai.com/v1"
    online_model: str = "gpt-4o-mini"
    online_api_key_env: str = "LUX_API_KEY"   # key is read from env/keyring only
    temperature: float = 0.7
    history_limit: int = 20                   # messages sent to the model

    # Voice
    wake_word_enabled: bool = True
    wake_phrases: list = field(default_factory=lambda: ["hey lux", "lux"])
    vosk_model_path: str = ""                 # empty = auto (models/vosk-model-small-en-us-0.15)
    whisper_model: str = "base.en"            # tiny.en | base.en | small.en
    mic_device: int | None = None             # None = system default microphone
    tts_engine: str = "auto"                  # auto | piper | sapi
    piper_exe: str = ""                       # empty = auto (models/piper/piper.exe)
    piper_voice: str = ""                     # empty = auto (models/en_US-lessac-medium.onnx)
    voice_rate: int = 0                       # SAPI rate -10..10
    speak_responses: bool = True
    follow_up_listening: bool = True          # keep listening after a reply

    # Behaviour
    autostart: bool = False
    start_minimized: bool = True              # orb + tray only, panel hidden
    orb_position: list | None = None          # [x, y] restored on launch
    confirm_destructive: bool = True

    # ---- persistence -----------------------------------------------------
    @classmethod
    def path(cls) -> Path:
        return app_data_dir() / "config.json"

    @classmethod
    def load(cls) -> "Config":
        path = cls.path()
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
                return cls(**{k: v for k, v in data.items() if k in known})
            except (ValueError, TypeError, OSError):
                pass  # corrupt config -> fall back to defaults, never crash
        return cls()

    def save(self) -> None:
        tmp = self.path().with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(self.path())

    # ---- resolved model paths -------------------------------------------
    def resolved_vosk_model(self) -> Path:
        if self.vosk_model_path:
            return Path(self.vosk_model_path)
        return models_dir() / "vosk-model-small-en-us-0.15"

    def resolved_piper_exe(self) -> Path:
        if self.piper_exe:
            return Path(self.piper_exe)
        name = "piper.exe" if sys.platform == "win32" else "piper"
        return models_dir() / "piper" / name

    def resolved_piper_voice(self) -> Path:
        if self.piper_voice:
            return Path(self.piper_voice)
        return models_dir() / "en_US-lessac-medium.onnx"

    def online_api_key(self) -> str:
        key = os.environ.get(self.online_api_key_env, "").strip()
        if key:
            return key
        try:
            import keyring  # optional; Windows Credential Manager

            return (keyring.get_password("LUX", "online_api_key") or "").strip()
        except Exception:
            return ""
