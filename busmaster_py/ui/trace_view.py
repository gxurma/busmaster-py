"""Trace view: high-throughput virtual table of CAN frames.

Uses a :class:`QAbstractTableModel` backed by a plain list so ``QTableView``
only paints visible rows. Supports append (time-scroll) and overwrite (one row
per unique ID) modes, plus optional interpreted (DBC-decoded) columns.
"""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import QAbstractTableModel, QModelIndex, Qt, QVariant
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ..core.types import CanFrame, FrameDirection
from ..database.dbc import DbcDatabase

_COLUMNS = ["Time", "Chn", "Dir", "CAN ID", "Type", "DLC", "Data", "Name"]


class TraceModel(QAbstractTableModel):
    def __init__(self, db: DbcDatabase, max_rows: int = 20000) -> None:
        super().__init__()
        self._rows: list[CanFrame] = []
        self._overwrite = False
        self._by_id: dict[int, int] = {}
        self._db = db
        self._max_rows = max_rows
        self._t0: Optional[float] = None

    # -- config --------------------------------------------------------
    def set_overwrite(self, on: bool) -> None:
        self.beginResetModel()
        self._overwrite = on
        self._rows.clear()
        self._by_id.clear()
        self.endResetModel()

    def clear(self) -> None:
        self.beginResetModel()
        self._rows.clear()
        self._by_id.clear()
        self._t0 = None
        self.endResetModel()

    # -- ingest --------------------------------------------------------
    def add_frames(self, frames: list[CanFrame]) -> None:
        if not frames:
            return
        if self._t0 is None:
            self._t0 = frames[0].timestamp
        if self._overwrite:
            for f in frames:
                key = (f.can_id << 1) | (1 if f.is_extended else 0)
                if key in self._by_id:
                    self._rows[self._by_id[key]] = f
                else:
                    self._by_id[key] = len(self._rows)
                    self.beginInsertRows(QModelIndex(), len(self._rows), len(self._rows))
                    self._rows.append(f)
                    self.endInsertRows()
            top = self.index(0, 0)
            bottom = self.index(len(self._rows) - 1, len(_COLUMNS) - 1)
            self.dataChanged.emit(top, bottom)
        else:
            start = len(self._rows)
            self.beginInsertRows(QModelIndex(), start, start + len(frames) - 1)
            self._rows.extend(frames)
            self.endInsertRows()
            if len(self._rows) > self._max_rows:
                drop = len(self._rows) - self._max_rows
                self.beginRemoveRows(QModelIndex(), 0, drop - 1)
                del self._rows[:drop]
                self.endRemoveRows()

    # -- Qt model API --------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return len(_COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):  # noqa: N802
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return _COLUMNS[section]
        return QVariant()

    def data(self, index, role=Qt.DisplayRole):  # noqa: N802
        if not index.isValid():
            return QVariant()
        frame = self._rows[index.row()]
        col = index.column()
        if role == Qt.DisplayRole:
            return self._cell(frame, col)
        if role == Qt.ForegroundRole:
            if frame.is_error:
                return QColor("#c0392b")
            if frame.direction is FrameDirection.TX:
                return QColor("#2e86de")
        return QVariant()

    def _cell(self, frame: CanFrame, col: int):
        rel = frame.timestamp - (self._t0 or frame.timestamp)
        if col == 0:
            return f"{rel:.4f}"
        if col == 1:
            return str(frame.channel)
        if col == 2:
            return frame.direction.value
        if col == 3:
            return frame.id_hex
        if col == 4:
            parts = []
            parts.append("X" if frame.is_extended else "S")
            if frame.is_fd:
                parts.append("FD")
            if frame.is_remote:
                parts.append("RTR")
            if frame.is_error:
                parts.append("ERR")
            return " ".join(parts)
        if col == 5:
            return str(frame.dlc)
        if col == 6:
            return frame.data_hex
        if col == 7:
            if self._db.loaded:
                return self._db.get_message_name(frame) or ""
            return ""
        return ""


class TraceView(QWidget):
    def __init__(self, db: DbcDatabase) -> None:
        super().__init__()
        self._db = db
        self.model = TraceModel(db)
        self._autoscroll = True

        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(6, 240)
        self.table.verticalHeader().setDefaultSectionSize(20)
        self.table.setShowGrid(False)

        overwrite = QCheckBox("Overwrite mode")
        overwrite.toggled.connect(self.model.set_overwrite)
        autoscroll = QCheckBox("Auto-scroll")
        autoscroll.setChecked(True)
        autoscroll.toggled.connect(self._set_autoscroll)
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self.model.clear)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("Trace"))
        bar.addStretch(1)
        bar.addWidget(overwrite)
        bar.addWidget(autoscroll)
        bar.addWidget(clear_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(bar)
        layout.addWidget(self.table)

    def _set_autoscroll(self, on: bool) -> None:
        self._autoscroll = on

    def add_frames(self, frames: list[CanFrame]) -> None:
        self.model.add_frames(frames)
        if self._autoscroll and not self.model._overwrite and frames:
            self.table.scrollToBottom()
