"""Transmit view: manual and cyclic frame transmission."""
from __future__ import annotations

from typing import Callable

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.types import CanFrame, CanFrameFlags

_COLS = ["Enabled", "CAN ID (hex)", "Ext", "FD", "DLC", "Data (hex)", "Cycle (ms)", "Send"]


class TransmitView(QWidget):
    def __init__(self, send_fn: Callable[[CanFrame], None]) -> None:
        super().__init__()
        self._send_fn = send_fn
        self._timers: dict[int, QTimer] = {}

        self.table = QTableWidget(0, len(_COLS))
        self.table.setHorizontalHeaderLabels(_COLS)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)

        add_btn = QPushButton("Add message")
        add_btn.clicked.connect(self.add_row)
        del_btn = QPushButton("Remove selected")
        del_btn.clicked.connect(self.remove_selected)

        bar = QHBoxLayout()
        bar.addWidget(add_btn)
        bar.addWidget(del_btn)
        bar.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(bar)
        layout.addWidget(self.table)

        self.table.itemChanged.connect(self._on_item_changed)
        self.add_row()

    def add_row(self) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        enabled = QTableWidgetItem()
        enabled.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
        enabled.setCheckState(Qt.Unchecked)
        self.table.setItem(r, 0, enabled)
        self.table.setItem(r, 1, QTableWidgetItem("100"))
        for col in (2, 3):
            it = QTableWidgetItem()
            it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            it.setCheckState(Qt.Unchecked)
            self.table.setItem(r, col, it)
        self.table.setItem(r, 4, QTableWidgetItem("8"))
        self.table.setItem(r, 5, QTableWidgetItem("00 11 22 33 44 55 66 77"))
        self.table.setItem(r, 6, QTableWidgetItem("100"))
        btn = QPushButton("Send")
        btn.clicked.connect(lambda _, row=r: self.send_row(self._row_of(btn)))
        self.table.setCellWidget(r, 7, btn)
        enabled.setData(Qt.UserRole, id(enabled))

    def _row_of(self, widget) -> int:
        for r in range(self.table.rowCount()):
            if self.table.cellWidget(r, 7) is widget:
                return r
        return -1

    def remove_selected(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedItems()}, reverse=True)
        for r in rows:
            self._stop_timer(r)
            self.table.removeRow(r)

    def _build_frame(self, row: int) -> CanFrame | None:
        try:
            can_id = int(self.table.item(row, 1).text(), 16)
        except (ValueError, AttributeError):
            return None
        ext = self.table.item(row, 2).checkState() == Qt.Checked
        fd = self.table.item(row, 3).checkState() == Qt.Checked
        data_text = self.table.item(row, 5).text() if self.table.item(row, 5) else ""
        try:
            data = bytes(int(b, 16) for b in data_text.split())
        except ValueError:
            data = b""
        flags = CanFrameFlags.NONE
        if ext:
            flags |= CanFrameFlags.EXTENDED
        if fd:
            flags |= CanFrameFlags.FD | CanFrameFlags.BRS
        return CanFrame(can_id=can_id, data=data, flags=flags)

    def send_row(self, row: int) -> None:
        frame = self._build_frame(row)
        if frame is not None:
            self._send_fn(frame)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        row = item.row()
        if item.checkState() == Qt.Checked:
            self._start_timer(row)
        else:
            self._stop_timer(row)

    def _start_timer(self, row: int) -> None:
        self._stop_timer(row)
        try:
            interval = int(self.table.item(row, 6).text())
        except (ValueError, AttributeError):
            interval = 100
        timer = QTimer(self)
        timer.setInterval(max(1, interval))
        timer.timeout.connect(lambda r=row: self.send_row(r))
        timer.start()
        self._timers[row] = timer

    def _stop_timer(self, row: int) -> None:
        t = self._timers.pop(row, None)
        if t:
            t.stop()
            t.deleteLater()

    def stop_all(self) -> None:
        for r in list(self._timers):
            self._stop_timer(r)
