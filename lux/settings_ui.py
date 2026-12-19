"""Settings dialog: microphone, voice, wake word, AI model, startup."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .config import Config
from .voice import list_microphones

STYLE = """
QDialog { background: #0a0a0d; color: #ececf1; font-family: 'Segoe UI', sans-serif; }
QLabel { color: #c9c9d4; }
QLineEdit, QComboBox, QSpinBox {
    background: #15151b; border: 1px solid #26262f; border-radius: 8px;
    padding: 7px 10px; color: #ececf1;
}
QPushButton {
    background: #1a1a22; border: 1px solid #2c2c38; border-radius: 8px;
    padding: 7px 12px; color: #ececf1;
}
QPushButton:hover { background: #23232f; }
QCheckBox { color: #ececf1; }
"""


class SettingsDialog(QDialog):
    download_models_requested = Signal()
    test_voice_requested = Signal()
    test_ai_requested = Signal()

    def __init__(self, config: Config, parent=None):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("LUX Settings")
        self.setMinimumWidth(520)
        self.setStyleSheet(STYLE)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.user_name = QLineEdit(config.user_name)
        form.addRow("Your name", self.user_name)

        self.provider = QComboBox()
        self.provider.addItem("Local — Ollama (private, offline)", "ollama")
        self.provider.addItem("Online — OpenAI-compatible API", "online")
        self.provider.setCurrentIndex(0 if config.provider == "ollama" else 1)
        form.addRow("Intelligence", self.provider)

        self.ollama_model = QLineEdit(config.ollama_model)
        self.ollama_model.setToolTip("Lightweight picks for i5/12GB: qwen2.5:3b, llama3.2:3b, phi3:mini")
        form.addRow("Ollama model", self.ollama_model)

        self.ollama_url = QLineEdit(config.ollama_url)
        form.addRow("Ollama URL", self.ollama_url)

        self.online_base_url = QLineEdit(config.online_base_url)
        form.addRow("Online API URL", self.online_base_url)

        self.online_model = QLineEdit(config.online_model)
        form.addRow("Online model", self.online_model)

        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText(
            f"Leave blank to use ${config.online_api_key_env} — saved keys go to Windows Credential Manager"
        )
        form.addRow("Online API key", self.api_key)

        self.whisper_model = QComboBox()
        for name, label in [("tiny.en", "tiny.en — fastest"),
                            ("base.en", "base.en — recommended"),
                            ("small.en", "small.en — most accurate, slower")]:
            self.whisper_model.addItem(label, name)
        index = self.whisper_model.findData(config.whisper_model)
        self.whisper_model.setCurrentIndex(max(0, index))
        form.addRow("Speech recognition", self.whisper_model)

        self.mic = QComboBox()
        self.mic.addItem("System default microphone", None)
        for device_index, name in list_microphones():
            self.mic.addItem(name, device_index)
        mic_index = self.mic.findData(config.mic_device)
        self.mic.setCurrentIndex(max(0, mic_index))
        form.addRow("Microphone", self.mic)

        self.tts_engine = QComboBox()
        self.tts_engine.addItem("Auto — Piper if downloaded, else Windows voice", "auto")
        self.tts_engine.addItem("Piper (natural, offline)", "piper")
        self.tts_engine.addItem("Windows SAPI voice", "sapi")
        tts_index = self.tts_engine.findData(config.tts_engine)
        self.tts_engine.setCurrentIndex(max(0, tts_index))
        form.addRow("Voice engine", self.tts_engine)

        self.voice_rate = QSpinBox()
        self.voice_rate.setRange(-10, 10)
        self.voice_rate.setValue(config.voice_rate)
        form.addRow("Windows voice rate", self.voice_rate)

        self.wake_enabled = QCheckBox("Wake word — “Hey Lux” / “Lux” (needs voice models)")
        self.wake_enabled.setChecked(config.wake_word_enabled)
        form.addRow("", self.wake_enabled)

        self.speak = QCheckBox("Speak replies aloud")
        self.speak.setChecked(config.speak_responses)
        form.addRow("", self.speak)

        self.follow_up = QCheckBox("Keep listening after each reply")
        self.follow_up.setChecked(config.follow_up_listening)
        form.addRow("", self.follow_up)

        self.autostart = QCheckBox("Start LUX automatically with Windows")
        self.autostart.setChecked(config.autostart)
        form.addRow("", self.autostart)

        self.start_minimized = QCheckBox("Start minimized (orb + tray only)")
        self.start_minimized.setChecked(config.start_minimized)
        form.addRow("", self.start_minimized)

        self.confirm = QCheckBox("Ask before destructive actions (delete, shutdown, install…)")
        self.confirm.setChecked(config.confirm_destructive)
        form.addRow("", self.confirm)

        layout.addLayout(form)

        actions = QHBoxLayout()
        download = QPushButton("Download voice models")
        download.setToolTip("Wake-word model (~40 MB) + Piper voice (~90 MB), one time")
        download.clicked.connect(self.download_models_requested.emit)
        actions.addWidget(download)
        test_voice = QPushButton("Test voice")
        test_voice.clicked.connect(self.test_voice_requested.emit)
        actions.addWidget(test_voice)
        test_ai = QPushButton("Test AI connection")
        test_ai.clicked.connect(self.test_ai_requested.emit)
        actions.addWidget(test_ai)
        layout.addLayout(actions)

        self.note = QLabel("")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ------------------------------------------------------------------
    def apply_to_config(self) -> str | None:
        """Write fields into the config. Returns an error message or None."""
        config = self.config
        config.user_name = self.user_name.text().strip() or "Frannzi"
        config.provider = self.provider.currentData()
        config.ollama_model = self.ollama_model.text().strip() or "qwen2.5:3b"
        config.ollama_url = self.ollama_url.text().strip() or "http://127.0.0.1:11434"
        config.online_base_url = self.online_base_url.text().strip()
        config.online_model = self.online_model.text().strip()
        config.whisper_model = self.whisper_model.currentData()
        config.mic_device = self.mic.currentData()
        config.tts_engine = self.tts_engine.currentData()
        config.voice_rate = self.voice_rate.value()
        config.wake_word_enabled = self.wake_enabled.isChecked()
        config.speak_responses = self.speak.isChecked()
        config.follow_up_listening = self.follow_up.isChecked()
        config.autostart = self.autostart.isChecked()
        config.start_minimized = self.start_minimized.isChecked()
        config.confirm_destructive = self.confirm.isChecked()
        config.greeting = f"Hello {config.user_name}, how can I help you?"

        key = self.api_key.text().strip()
        if key:
            try:
                import keyring

                keyring.set_password("LUX", "online_api_key", key)
            except Exception:
                return (
                    "Couldn't save the API key to Windows Credential Manager. "
                    f"Set the {config.online_api_key_env} environment variable instead. "
                    "The key was NOT saved to disk."
                )
        config.save()
        return None
