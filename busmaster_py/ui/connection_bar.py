"""Connection bar: driver picker, connect/disconnect, status."""
from __future__ import annotations

from typing import Callable

from PyQt5.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
)


class ConnectionBar(QFrame):
    def __init__(
        self,
        drivers: list[str],
        on_connect: Callable[[], None],
        on_disconnect: Callable[[], None],
        on_configure: Callable[[], None],
    ) -> None:
        super().__init__()
        self.setFrameShape(QFrame.StyledPanel)
        self._on_connect = on_connect
        self._on_disconnect = on_disconnect

        self.driver_combo = QComboBox()
        self.driver_combo.addItems(drivers or ["(no drivers)"])

        self.config_btn = QPushButton("Configure...")
        self.config_btn.clicked.connect(on_configure)
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.clicked.connect(self._toggle)
        self.status_label = QLabel("Offline")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.addWidget(QLabel("Driver:"))
        layout.addWidget(self.driver_combo)
        layout.addWidget(self.config_btn)
        layout.addWidget(self.connect_btn)
        layout.addStretch(1)
        layout.addWidget(self.status_label)

        self._connected = False

    @property
    def current_driver(self) -> str:
        return self.driver_combo.currentText()

    def _toggle(self) -> None:
        if self._connected:
            self._on_disconnect()
        else:
            self._on_connect()

    def set_connected(self, connected: bool) -> None:
        self._connected = connected
        self.connect_btn.setText("Disconnect" if connected else "Connect")
        self.driver_combo.setEnabled(not connected)
        self.config_btn.setEnabled(not connected)

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)
