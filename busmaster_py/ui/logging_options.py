"""Dialog to configure logging output: path, format and size-based rotation."""
from __future__ import annotations

import os
from typing import Optional

from PyQt5.QtWidgets import (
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

from ..logging.logger import LogFormat, numbered_path

_FILTERS = {
    LogFormat.CSV: ("CSV (*.csv)", ".csv"),
    LogFormat.BUSMASTER: ("BUSMASTER log (*.log)", ".log"),
    LogFormat.ASC: ("Vector ASC (*.asc)", ".asc"),
    LogFormat.BLF: ("BLF (*.blf)", ".blf"),
}


class LoggingOptionsDialog(QDialog):
    """Collects log path, format and optional max-size rotation settings."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Logging Options")
        self.setMinimumWidth(460)

        form = QFormLayout()

        # File format.
        self.format_combo = QComboBox()
        for fmt in (LogFormat.CSV, LogFormat.BUSMASTER, LogFormat.ASC, LogFormat.BLF):
            self.format_combo.addItem(_FILTERS[fmt][0].split(" (")[0], fmt)
        self.format_combo.currentIndexChanged.connect(self._sync_extension)
        form.addRow("Format:", self.format_combo)

        # Path + browse.
        path_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(browse)
        form.addRow("File:", path_row)

        # Rotation.
        self.rotate_check = QCheckBox("Split into multiple files by size")
        self.rotate_check.toggled.connect(self._toggle_rotation)
        form.addRow("", self.rotate_check)

        size_row = QHBoxLayout()
        self.size_spin = QSpinBox()
        self.size_spin.setRange(1, 1_000_000)
        self.size_spin.setValue(10)
        self.size_spin.valueChanged.connect(self._update_preview)
        self.unit_combo = QComboBox()
        self.unit_combo.addItem("KB", 1024)
        self.unit_combo.addItem("MB", 1024 * 1024)
        self.unit_combo.addItem("GB", 1024 * 1024 * 1024)
        self.unit_combo.setCurrentIndex(1)  # MB
        self.unit_combo.currentIndexChanged.connect(self._update_preview)
        size_row.addWidget(self.size_spin, 1)
        size_row.addWidget(self.unit_combo)
        form.addRow("Max file size:", size_row)

        self.preview = QLabel("")
        self.preview.setWordWrap(True)
        self.preview.setStyleSheet("color: gray;")
        form.addRow("Naming:", self.preview)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.path_edit.textChanged.connect(self._update_preview)
        self._toggle_rotation(False)
        self._update_preview()

    # -- helpers -------------------------------------------------------
    def _current_ext(self) -> str:
        return _FILTERS[self.format_combo.currentData()][1]

    def _sync_extension(self) -> None:
        path = self.path_edit.text().strip()
        if path:
            root, _ = os.path.splitext(path)
            self.path_edit.setText(root + self._current_ext())
        self._update_preview()

    def _browse(self) -> None:
        fmt = self.format_combo.currentData()
        flt = _FILTERS[fmt][0]
        path, _ = QFileDialog.getSaveFileName(self, "Log File", "", flt)
        if path:
            if not path.lower().endswith(self._current_ext()):
                path += self._current_ext()
            self.path_edit.setText(path)

    def _toggle_rotation(self, on: bool) -> None:
        self.size_spin.setEnabled(on)
        self.unit_combo.setEnabled(on)
        self._update_preview()

    def _update_preview(self) -> None:
        path = self.path_edit.text().strip()
        if not path:
            self.preview.setText("Select a file to see the naming pattern.")
            return
        if self.rotate_check.isChecked():
            example = f"{os.path.basename(numbered_path(path, 1))}, " \
                      f"{os.path.basename(numbered_path(path, 2))}, ..."
            self.preview.setText(f"Files will be numbered: {example}")
        else:
            self.preview.setText(f"Single file: {os.path.basename(path)}")

    def _on_accept(self) -> None:
        if not self.path_edit.text().strip():
            self.path_edit.setFocus()
            return
        self.accept()

    # -- results -------------------------------------------------------
    def result_path(self) -> str:
        path = self.path_edit.text().strip()
        if path and not path.lower().endswith(self._current_ext()):
            path += self._current_ext()
        return path

    def result_format(self) -> LogFormat:
        return self.format_combo.currentData()

    def result_max_size(self) -> int:
        if not self.rotate_check.isChecked():
            return 0
        return self.size_spin.value() * self.unit_combo.currentData()
