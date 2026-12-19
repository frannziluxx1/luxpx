"""LUX application controller: orb + panel + tray + voice + engine wiring."""
from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QObject, QThread, Signal, Slot
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import models
from .ai import Engine
from .config import Config, app_data_dir
from .memory import Memory
from .orb import OrbState, OrbWidget
from .panel import Panel
from .settings_ui import SettingsDialog
from .voice import SpeechToText, TextToSpeech, VoiceError, record_until_silence
from .wakeword import WakeWordListener

log = logging.getLogger("lux")


def setup_logging() -> None:
    handler = RotatingFileHandler(
        app_data_dir() / "lux.log", maxBytes=512_000, backupCount=2, encoding="utf-8"
    )
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(message)s")


def make_tray_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QRadialGradient(24, 22, 44)
    gradient.setColorAt(0.0, QColor(255, 255, 255))
    gradient.setColorAt(0.35, QColor(150, 175, 255))
    gradient.setColorAt(1.0, QColor(10, 12, 24))
    painter.setBrush(gradient)
    painter.setPen(QColor(255, 255, 255, 90))
    painter.drawEllipse(6, 6, 52, 52)
    painter.end()
    return QIcon(pixmap)


def set_autostart(enabled: bool) -> None:
    """Register/unregister LUX in HKCU Run (current user, no admin needed)."""
    if sys.platform != "win32":
        return
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0,
                        winreg.KEY_SET_VALUE) as key:
        if enabled:
            if getattr(sys, "frozen", False):
                command = f'"{sys.executable}" --minimized'
            else:
                command = f'"{sys.executable}" -m lux --minimized'
            winreg.SetValueEx(key, "LUX", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "LUX")
            except FileNotFoundError:
                pass


class ConfirmBridge(QObject):
    """Lets worker threads ask the GUI thread for confirmation."""
    requested = Signal(str)

    def __init__(self):
        super().__init__()
        self._event = threading.Event()
        self._result = False
        self.requested.connect(self._ask)

    def ask(self, question: str) -> bool:
        if QThread.currentThread() == self.thread():
            return self._show(question)
        self._event.clear()
        self.requested.emit(question)
        self._event.wait(timeout=120)
        return self._result

    @Slot(str)
    def _ask(self, question: str) -> None:
        self._result = self._show(question)
        self._event.set()

    @staticmethod
    def _show(question: str) -> bool:
        box = QMessageBox()
        box.setWindowTitle("LUX — confirmation")
        box.setText(question)
        box.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes


class Controller(QObject):
    # Worker -> GUI signals
    state_changed = Signal(object)       # OrbState
    status_changed = Signal(str)
    user_said = Signal(str)
    lux_said = Signal(str)
    system_note = Signal(str)
    wake_detected = Signal()

    def __init__(self, app: QApplication, start_minimized: bool):
        super().__init__()
        self.app = app
        self.config = Config.load()
        self.memory = Memory()
        self.engine = Engine(self.config, self.memory)
        self.stt = SpeechToText(self.config)
        self.tts = TextToSpeech(self.config)
        self.confirm_bridge = ConfirmBridge()
        self._busy = threading.Lock()
        # Serialises AI answers so a typed question can never overlap a
        # voice conversation (and its TTS) already in progress.
        self._answer_lock = threading.Lock()
        self._conversation_active = False

        self.orb = OrbWidget()
        self.orb.place_default(self.config.orb_position)
        self.panel = Panel()

        self.wake = WakeWordListener(
            self.config,
            on_wake=lambda: self.wake_detected.emit(),
            on_error=lambda msg: self.system_note.emit(msg),
        )

        self._wire()
        self._build_tray()

        self.orb.show()
        if not start_minimized and not self.config.start_minimized:
            self.panel.show()
        if self.config.wake_word_enabled:
            self.wake.start()
        self._first_run_notes()
        log.info("LUX started (provider=%s)", self.config.provider)

    # ------------------------------------------------------------------
    def _wire(self) -> None:
        self.orb.clicked.connect(self._orb_clicked)
        self.orb.double_clicked.connect(lambda: self.start_voice_turn(greet=False))
        self.orb.listen_requested.connect(lambda: self.start_voice_turn(greet=False))
        self.orb.settings_requested.connect(self.open_settings)
        self.orb.quit_requested.connect(self.quit)
        self.orb.moved.connect(self._orb_moved)

        self.panel.message_submitted.connect(self.handle_text)
        self.panel.mic_clicked.connect(self._mic_clicked)
        self.panel.settings_clicked.connect(self.open_settings)

        self.state_changed.connect(self.orb.set_state)
        self.status_changed.connect(self.panel.set_status)
        self.user_said.connect(self.panel.add_user_message)
        self.lux_said.connect(self.panel.add_assistant_message)
        self.system_note.connect(self.panel.add_system_note)
        self.wake_detected.connect(lambda: self.start_voice_turn(greet=True))

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(make_tray_icon(), self)
        self.tray.setToolTip("LUX — personal AI assistant")
        menu = QMenu()
        open_action = QAction("Open LUX", self)
        open_action.triggered.connect(self.show_panel)
        talk_action = QAction("Talk to LUX", self)
        talk_action.triggered.connect(lambda: self.start_voice_turn(greet=False))
        settings_action = QAction("Settings", self)
        settings_action.triggered.connect(self.open_settings)
        quit_action = QAction("Quit LUX", self)
        quit_action.triggered.connect(self.quit)
        menu.addActions([open_action, talk_action, settings_action])
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.show_panel()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None
        )
        self.tray.show()

    def _first_run_notes(self) -> None:
        if not models.voice_models_ready():
            self.panel.add_system_note(
                "Welcome to LUX. For the “Hey Lux” wake word and natural voice, "
                "open Settings → Download voice models (one time, ~130 MB). "
                "Until then, click the orb and use Talk / type."
            )
        ok, message = self.engine.health()
        self.panel.set_status(message if ok else "Ready — AI offline, commands still work")
        if not ok:
            self.panel.add_system_note(message)
        for message in self.memory.recent_messages(6):
            if message["role"] == "user":
                self.panel.add_user_message(message["content"])
            else:
                self.panel.add_assistant_message(message["content"])

    # ------------------------------------------------------------------
    def show_panel(self) -> None:
        self.panel.show()
        self.panel.raise_()
        self.panel.activateWindow()
        self.panel.input.setFocus()

    def _orb_clicked(self) -> None:
        if self.tts.speaking:
            self.tts.stop()  # click while speaking = interrupt
            self.state_changed.emit(OrbState.IDLE)
            return
        if self.panel.isVisible():
            self.panel.hide()
        else:
            self.show_panel()

    def _mic_clicked(self) -> None:
        if self.tts.speaking:
            self.tts.stop()
            self.state_changed.emit(OrbState.IDLE)
        else:
            self.start_voice_turn(greet=False)

    def _orb_moved(self, x: int, y: int) -> None:
        self.config.orb_position = [x, y]
        self.config.save()

    # ------------------------------------------------------------------
    # Text path
    # ------------------------------------------------------------------
    def handle_text(self, text: str) -> None:
        self.user_said.emit(text)
        # Typed questions get spoken replies too: whether LUX speaks is
        # governed by the "Speak replies aloud" setting, not by whether
        # the question arrived by voice or keyboard. (This used to pass
        # False, so AI responses were shown but never sent to Piper —
        # only the greeting, which calls _speak directly, was heard.)
        threading.Thread(target=self._answer, args=(text,),
                         name="lux-answer", daemon=True).start()

    def _answer(self, text: str) -> str:
        with self._answer_lock:
            self.state_changed.emit(OrbState.THINKING)
            self.status_changed.emit("Thinking…")
            try:
                reply = self.engine.handle(text, self.confirm_bridge.ask)
            except Exception as exc:  # engine already guards; belt and braces
                log.exception("engine failure")
                reply = f"Something went wrong: {exc}"
            if reply:
                self.lux_said.emit(reply)
                if self.config.speak_responses:
                    self._speak(reply)
            self.state_changed.emit(OrbState.IDLE)
            self.status_changed.emit("Ready")
            return reply

    def _speak(self, text: str) -> None:
        self.state_changed.emit(OrbState.SPEAKING)
        self.status_changed.emit("Speaking… (click the orb to interrupt)")
        try:
            self.tts.speak(text)
        except Exception as exc:
            self.system_note.emit(f"Voice output failed: {exc}")
        finally:
            self.state_changed.emit(OrbState.IDLE)

    # ------------------------------------------------------------------
    # Voice path: wake word / Talk -> greet -> listen -> answer -> repeat
    # ------------------------------------------------------------------
    def start_voice_turn(self, greet: bool) -> None:
        if not self._busy.acquire(blocking=False):
            return  # already in a voice conversation
        self.tts.stop()
        threading.Thread(target=self._voice_loop, args=(greet,),
                         name="lux-voice", daemon=True).start()

    def _voice_loop(self, greet: bool) -> None:
        self._conversation_active = True
        self.wake.pause()
        try:
            if greet:
                self.lux_said.emit(self.config.greeting)
                if self.config.speak_responses:
                    self._speak(self.config.greeting)
            while True:
                self.state_changed.emit(OrbState.LISTENING)
                self.status_changed.emit("Listening…")
                try:
                    audio = record_until_silence(self.config)
                except VoiceError as exc:
                    self.system_note.emit(str(exc))
                    break
                if audio is None:
                    self.status_changed.emit("Ready")
                    break
                self.state_changed.emit(OrbState.THINKING)
                self.status_changed.emit("Transcribing…")
                try:
                    text = self.stt.transcribe(audio)
                except VoiceError as exc:
                    self.system_note.emit(str(exc))
                    break
                if not text:
                    break
                self.user_said.emit(text)
                if text.strip().lower().strip(".!?") in (
                    "stop", "goodbye", "bye", "that's all", "that is all",
                    "never mind", "cancel",
                ):
                    reply = f"Okay, {self.config.user_name}. I'll be here."
                    self.lux_said.emit(reply)
                    if self.config.speak_responses:
                        self._speak(reply)
                    break
                self._answer(text)
                if not self.config.follow_up_listening:
                    break
        finally:
            self._conversation_active = False
            self.state_changed.emit(OrbState.IDLE)
            self.status_changed.emit("Ready")
            if self.config.wake_word_enabled:
                self.wake.resume()
            self._busy.release()

    # ------------------------------------------------------------------
    def open_settings(self) -> None:
        dialog = SettingsDialog(self.config, self.panel)
        dialog.download_models_requested.connect(
            lambda: self._download_models(dialog))
        dialog.test_voice_requested.connect(self._test_voice)
        dialog.test_ai_requested.connect(lambda: self._test_ai(dialog))
        if dialog.exec():
            error = dialog.apply_to_config()
            if error:
                QMessageBox.warning(self.panel, "LUX Settings", error)
            try:
                set_autostart(self.config.autostart)
            except OSError as exc:
                QMessageBox.warning(self.panel, "LUX Settings",
                                    f"Couldn't update Windows startup: {exc}")
            self.stt = SpeechToText(self.config)
            self.tts = TextToSpeech(self.config)
            self.wake.stop()
            if self.config.wake_word_enabled:
                self.wake = WakeWordListener(
                    self.config,
                    on_wake=lambda: self.wake_detected.emit(),
                    on_error=lambda msg: self.system_note.emit(msg),
                )
                self.wake.start()
            self.panel.set_status("Settings saved")

    def _download_models(self, dialog: SettingsDialog) -> None:
        dialog.note.setText("Downloading voice models… this can take a few minutes.")

        def work():
            try:
                result = models.download_voice_models(
                    progress=lambda msg: self.system_note.emit(msg))
            except Exception as exc:
                result = f"Download failed: {exc}"
            self.system_note.emit(result)
            self.status_changed.emit("Ready")

        threading.Thread(target=work, name="lux-download", daemon=True).start()

    def _test_voice(self) -> None:
        threading.Thread(
            target=self._speak,
            args=(f"Hello {self.config.user_name}, this is LUX. "
                  "Your voice setup is working.",),
            name="lux-test-voice", daemon=True,
        ).start()

    def _test_ai(self, dialog: SettingsDialog) -> None:
        ok, message = self.engine.health()
        dialog.note.setText(("✓ " if ok else "✗ ") + message)

    # ------------------------------------------------------------------
    def quit(self) -> None:
        self.wake.stop()
        self.tts.stop()
        self.memory.close()
        self.tray.hide()
        self.app.quit()


def run(argv: list[str] | None = None) -> int:
    setup_logging()
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("LUX")
    app.setQuitOnLastWindowClosed(False)  # tray/orb keep it alive

    from PySide6.QtCore import QLockFile

    lock = QLockFile(str(app_data_dir() / "lux.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.information(None, "LUX", "LUX is already running — look for the orb.")
        return 0

    start_minimized = "--minimized" in (argv or sys.argv)
    controller = Controller(app, start_minimized=start_minimized)
    app.aboutToQuit.connect(controller.wake.stop)
    return app.exec()
