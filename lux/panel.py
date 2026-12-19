"""The LUX assistant panel: chat history, text input, voice controls.

Premium black interface. Closing the panel hides it to the tray; the orb
and wake word keep running.
"""
from __future__ import annotations

import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

STYLE = """
QWidget { background: #0a0a0d; color: #ececf1; font-family: 'Segoe UI', sans-serif; }
QTextBrowser { background: #0a0a0d; border: none; font-size: 14px; }
QLineEdit {
    background: #15151b; border: 1px solid #26262f; border-radius: 12px;
    padding: 10px 14px; font-size: 14px; color: #ececf1;
}
QLineEdit:focus { border-color: #4a5a8a; }
QPushButton {
    background: #1a1a22; border: 1px solid #2c2c38; border-radius: 12px;
    padding: 9px 14px; font-size: 13px; color: #ececf1;
}
QPushButton:hover { background: #23232f; }
QPushButton:pressed { background: #2c2c3a; }
QPushButton#mic { background: #1d2a4a; border-color: #33509e; }
QPushButton#mic:hover { background: #24365f; }
QLabel#title { font-size: 19px; font-weight: 600; letter-spacing: 4px; }
QLabel#status { color: #8b8b99; font-size: 12px; }
"""


class Panel(QWidget):
    message_submitted = Signal(str)
    mic_clicked = Signal()
    stop_clicked = Signal()
    settings_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("LUX")
        self.resize(430, 640)
        self.setMinimumSize(360, 480)
        self.setStyleSheet(STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("L U X")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        settings_button = QPushButton("Settings")
        settings_button.clicked.connect(self.settings_clicked.emit)
        header.addWidget(settings_button)
        layout.addLayout(header)

        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("status")
        layout.addWidget(self.status_label)

        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        layout.addWidget(self.chat, stretch=1)

        input_row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask LUX, or say “Hey Lux”…")
        self.input.returnPressed.connect(self._submit)
        input_row.addWidget(self.input, stretch=1)

        self.mic_button = QPushButton("Talk")
        self.mic_button.setObjectName("mic")
        self.mic_button.setToolTip("Speak to LUX (click again to stop speech)")
        self.mic_button.clicked.connect(self.mic_clicked.emit)
        input_row.addWidget(self.mic_button)

        send_button = QPushButton("Send")
        send_button.clicked.connect(self._submit)
        input_row.addWidget(send_button)
        layout.addLayout(input_row)

    # ------------------------------------------------------------------
    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.message_submitted.emit(text)

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def add_user_message(self, text: str) -> None:
        self.chat.append(
            '<table align="right" cellspacing="0" cellpadding="0" '
            'style="margin:6px 0;"><tr>'
            '<td bgcolor="#1d2a4a" style="color:#e8eeff; padding:8px 12px;">'
            f"{html.escape(text)}</td></tr></table>"
            '<br clear="all">'
        )
        self._scroll_to_bottom()

    def add_assistant_message(self, text: str) -> None:
        body = html.escape(text).replace("\n", "<br>")
        self.chat.append(
            '<div style="margin:6px 0;">'
            '<span style="color:#9db4ff; font-weight:600;">LUX&nbsp;&nbsp;</span>'
            f'<span style="color:#ececf1;">{body}</span></div>'
        )
        self._scroll_to_bottom()

    def add_system_note(self, text: str) -> None:
        body = html.escape(text).replace("\n", "<br>")
        self.chat.append(
            f'<div style="color:#8b8b99; font-size:12px; margin:6px 0;">{body}</div>'
        )
        self._scroll_to_bottom()

    def _scroll_to_bottom(self) -> None:
        scrollbar = self.chat.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def closeEvent(self, event: QCloseEvent) -> None:
        # Hide to tray instead of quitting; quit lives in tray/orb menus.
        event.ignore()
        self.hide()
