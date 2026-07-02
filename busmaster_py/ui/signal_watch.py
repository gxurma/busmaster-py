"""Signal watch view: live decoded signal values from the loaded DBC.

Includes a signal-selection dialog so the user can pick exactly which signals
to watch instead of showing every decoded signal.
"""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.types import CanFrame
from ..database.signal_decode import SignalWatch

_COLS = ["Message", "Signal", "Value", "Unit"]


class SignalSelectDialog(QDialog):
    """Tree of all DBC messages/signals with checkboxes to pick what to watch."""

    def __init__(self, watch: SignalWatch, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Select Signals to Watch")
        self.resize(420, 520)
        self._watch = watch

        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter messages / signals…")
        self.search.textChanged.connect(self._apply_filter)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Message / Signal"])
        self.tree.setColumnCount(1)

        btn_all = QPushButton("Select All")
        btn_none = QPushButton("Select None")
        btn_all.clicked.connect(lambda: self._set_all(Qt.Checked))
        btn_none.clicked.connect(lambda: self._set_all(Qt.Unchecked))

        sel_row = QHBoxLayout()
        sel_row.addWidget(btn_all)
        sel_row.addWidget(btn_none)
        sel_row.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.tree)
        layout.addLayout(sel_row)
        layout.addWidget(buttons)

        self._populate()

    def _populate(self) -> None:
        self.tree.clear()
        selected = self._watch.selected  # None == everything selected
        for spec in self._watch.db.list_message_specs():
            msg_item = QTreeWidgetItem(self.tree, [spec.name])
            msg_item.setFlags(msg_item.flags() | Qt.ItemIsAutoTristate | Qt.ItemIsUserCheckable)
            msg_item.setData(0, Qt.UserRole, None)
            for sig in spec.signals:
                key = f"{spec.name}.{sig.name}"
                child = QTreeWidgetItem(msg_item, [sig.name])
                child.setFlags(child.flags() | Qt.ItemIsUserCheckable)
                checked = selected is None or key in selected
                child.setCheckState(0, Qt.Checked if checked else Qt.Unchecked)
                child.setData(0, Qt.UserRole, key)
        self.tree.expandAll()

    def _apply_filter(self, text: str) -> None:
        text = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            msg_item = self.tree.topLevelItem(i)
            msg_match = text in msg_item.text(0).lower()
            visible_children = 0
            for j in range(msg_item.childCount()):
                child = msg_item.child(j)
                show = not text or msg_match or text in child.text(0).lower()
                child.setHidden(not show)
                visible_children += int(show)
            msg_item.setHidden(bool(text) and not msg_match and visible_children == 0)

    def _set_all(self, state) -> None:
        for i in range(self.tree.topLevelItemCount()):
            msg_item = self.tree.topLevelItem(i)
            for j in range(msg_item.childCount()):
                child = msg_item.child(j)
                if not child.isHidden():
                    child.setCheckState(0, state)

    def selected_keys(self) -> set[str]:
        keys: set[str] = set()
        for i in range(self.tree.topLevelItemCount()):
            msg_item = self.tree.topLevelItem(i)
            for j in range(msg_item.childCount()):
                child = msg_item.child(j)
                if child.checkState(0) == Qt.Checked:
                    keys.add(child.data(0, Qt.UserRole))
        return keys


class SignalWatchView(QWidget):
    def __init__(self, watch: SignalWatch) -> None:
        super().__init__()
        self._watch = watch
        self._rows: dict[str, int] = {}

        self.select_btn = QPushButton("Select Signals…")
        self.select_btn.clicked.connect(self._open_selection)
        self.status = QLabel("Watching: all signals")

        header = QHBoxLayout()
        header.addWidget(QLabel("Signal Watch"))
        header.addStretch(1)
        header.addWidget(self.status)
        header.addWidget(self.select_btn)

        self.table = QTableWidget(0, len(_COLS))
        self.table.setHorizontalHeaderLabels(_COLS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(header)
        layout.addWidget(self.table)

    def _open_selection(self) -> None:
        if not self._watch.db.loaded:
            self.status.setText("Load a DBC to select signals")
            return
        dlg = SignalSelectDialog(self._watch, self)
        if dlg.exec_() == QDialog.Accepted:
            self._watch.set_selection(dlg.selected_keys())
            # Rebuild the table so de-selected rows disappear immediately.
            self.table.setRowCount(0)
            self._rows.clear()
            self._update_status()

    def _update_status(self) -> None:
        if self._watch.selected is None:
            self.status.setText("Watching: all signals")
        else:
            self.status.setText(f"Watching: {len(self._watch.selected)} signal(s)")

    def update_from_frame(self, frame: CanFrame) -> list:
        """Update the table and return the samples produced (for the graph)."""
        if not self._watch.db.loaded:
            return []
        samples = self._watch.update(frame)
        for sample in samples:
            key = f"{sample.message}.{sample.signal}"
            if key not in self._rows:
                r = self.table.rowCount()
                self.table.insertRow(r)
                self.table.setItem(r, 0, QTableWidgetItem(sample.message))
                self.table.setItem(r, 1, QTableWidgetItem(sample.signal))
                self.table.setItem(r, 2, QTableWidgetItem(""))
                self.table.setItem(r, 3, QTableWidgetItem(sample.unit))
                self._rows[key] = r
            r = self._rows[key]
            self.table.item(r, 2).setText(str(sample.value))
        return samples

    def clear(self) -> None:
        self._watch.clear()
        self.table.setRowCount(0)
        self._rows.clear()
