"""DBC database editor: create/edit messages and signals, save to .dbc.

A modeless dialog that operates on the shared :class:`DbcDatabase`. Messages
are listed on the left; the selected message's signals are edited on the right.
Message and signal properties are edited through small modal sub-dialogs.
"""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..database.dbc import DbcDatabase, MessageSpec, SignalSpec


def _opt_float(text: str) -> Optional[float]:
    text = text.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


class SignalEditDialog(QDialog):
    """Modal editor for a single signal."""

    def __init__(self, spec: Optional[SignalSpec], msg_len: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Signal" if spec is None else f"Edit signal — {spec.name}")
        self.setMinimumWidth(360)
        s = spec or SignalSpec(name="NewSignal", start=0, length=8)

        self.name = QLineEdit(s.name)
        self.start = QSpinBox()
        self.start.setRange(0, msg_len * 8 - 1 if msg_len else 511)
        self.start.setValue(s.start)
        self.length = QSpinBox()
        self.length.setRange(1, 64)
        self.length.setValue(s.length)
        self.byte_order = QComboBox()
        self.byte_order.addItems(["little_endian", "big_endian"])
        self.byte_order.setCurrentText(s.byte_order)
        self.signed = QCheckBox("Signed")
        self.signed.setChecked(s.is_signed)
        self.scale = QDoubleSpinBox()
        self.scale.setDecimals(6)
        self.scale.setRange(-1e9, 1e9)
        self.scale.setValue(s.scale)
        self.offset = QDoubleSpinBox()
        self.offset.setDecimals(6)
        self.offset.setRange(-1e12, 1e12)
        self.offset.setValue(s.offset)
        self.minimum = QLineEdit("" if s.minimum is None else str(s.minimum))
        self.maximum = QLineEdit("" if s.maximum is None else str(s.maximum))
        self.unit = QLineEdit(s.unit)
        self.comment = QLineEdit(s.comment)

        form = QFormLayout()
        form.addRow("Name", self.name)
        form.addRow("Start bit", self.start)
        form.addRow("Length (bits)", self.length)
        form.addRow("Byte order", self.byte_order)
        form.addRow("", self.signed)
        form.addRow("Scale (factor)", self.scale)
        form.addRow("Offset", self.offset)
        form.addRow("Minimum", self.minimum)
        form.addRow("Maximum", self.maximum)
        form.addRow("Unit", self.unit)
        form.addRow("Comment", self.comment)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _accept(self) -> None:
        if not self.name.text().strip():
            QMessageBox.warning(self, "Signal", "Name is required.")
            return
        self.accept()

    def result_spec(self) -> SignalSpec:
        return SignalSpec(
            name=self.name.text().strip(),
            start=self.start.value(),
            length=self.length.value(),
            byte_order=self.byte_order.currentText(),
            is_signed=self.signed.isChecked(),
            scale=self.scale.value(),
            offset=self.offset.value(),
            minimum=_opt_float(self.minimum.text()),
            maximum=_opt_float(self.maximum.text()),
            unit=self.unit.text().strip(),
            comment=self.comment.text().strip(),
        )


class MessagePropsDialog(QDialog):
    """Modal editor for message-level properties (not its signals)."""

    def __init__(self, spec: Optional[MessageSpec], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Message" if spec is None else f"Edit message — {spec.name}")
        self.setMinimumWidth(340)
        m = spec or MessageSpec(frame_id=0x100, name="NewMessage", length=8)

        self.name = QLineEdit(m.name)
        self.frame_id = QLineEdit(f"{m.frame_id:X}")
        self.extended = QCheckBox("Extended (29-bit)")
        self.extended.setChecked(m.is_extended)
        self.fd = QCheckBox("CAN FD")
        self.fd.setChecked(m.is_fd)
        self.length = QSpinBox()
        self.length.setRange(0, 64)
        self.length.setValue(m.length)
        self.cycle = QLineEdit("" if m.cycle_time is None else str(m.cycle_time))
        self.comment = QLineEdit(m.comment)

        form = QFormLayout()
        form.addRow("Name", self.name)
        form.addRow("Frame ID (hex)", self.frame_id)
        form.addRow("", self.extended)
        form.addRow("", self.fd)
        form.addRow("Length (bytes)", self.length)
        form.addRow("Cycle time (ms)", self.cycle)
        form.addRow("Comment", self.comment)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _accept(self) -> None:
        if not self.name.text().strip():
            QMessageBox.warning(self, "Message", "Name is required.")
            return
        try:
            int(self.frame_id.text(), 16)
        except ValueError:
            QMessageBox.warning(self, "Message", "Frame ID must be hexadecimal.")
            return
        self.accept()

    def apply_to(self, spec: MessageSpec) -> MessageSpec:
        """Return a copy of ``spec`` with edited props (keeps its signals)."""
        spec.name = self.name.text().strip()
        spec.frame_id = int(self.frame_id.text(), 16)
        spec.is_extended = self.extended.isChecked()
        spec.is_fd = self.fd.isChecked()
        spec.length = self.length.value()
        cyc = self.cycle.text().strip()
        spec.cycle_time = int(cyc) if cyc.isdigit() else None
        spec.comment = self.comment.text().strip()
        return spec


_SIG_COLS = ["Name", "Start", "Len", "Order", "Signed", "Scale", "Offset", "Unit"]


class DbcEditorDialog(QDialog):
    def __init__(self, db: DbcDatabase, parent=None, on_changed=None) -> None:
        super().__init__(parent)
        self.db = db
        self._on_changed = on_changed
        self.setWindowTitle("DBC Database Editor")
        self.resize(820, 560)

        if not db.available:
            QMessageBox.warning(self, "DBC", "cantools is not installed; editing unavailable.")
        if not db.loaded:
            db.new_database()

        # -- message list (left) --
        self.msg_list = QListWidget()
        self.msg_list.currentItemChanged.connect(lambda *_: self._load_signals())

        new_msg_btn = QPushButton("New")
        edit_msg_btn = QPushButton("Edit")
        del_msg_btn = QPushButton("Delete")
        new_msg_btn.clicked.connect(self._new_message)
        edit_msg_btn.clicked.connect(self._edit_message)
        del_msg_btn.clicked.connect(self._delete_message)
        msg_btns = QHBoxLayout()
        for b in (new_msg_btn, edit_msg_btn, del_msg_btn):
            msg_btns.addWidget(b)

        left = QVBoxLayout()
        left.addWidget(QLabel("Messages"))
        left.addWidget(self.msg_list)
        left.addLayout(msg_btns)
        left_w = QWidget()
        left_w.setLayout(left)
        left_w.setFixedWidth(280)

        # -- signal table (right) --
        self.sig_table = QTableWidget(0, len(_SIG_COLS))
        self.sig_table.setHorizontalHeaderLabels(_SIG_COLS)
        self.sig_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.sig_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.sig_table.doubleClicked.connect(lambda *_: self._edit_signal())

        add_sig_btn = QPushButton("Add signal")
        edit_sig_btn = QPushButton("Edit signal")
        del_sig_btn = QPushButton("Delete signal")
        add_sig_btn.clicked.connect(self._add_signal)
        edit_sig_btn.clicked.connect(self._edit_signal)
        del_sig_btn.clicked.connect(self._delete_signal)
        sig_btns = QHBoxLayout()
        for b in (add_sig_btn, edit_sig_btn, del_sig_btn):
            sig_btns.addWidget(b)
        sig_btns.addStretch(1)

        self.sig_label = QLabel("Signals")
        right = QVBoxLayout()
        right.addWidget(self.sig_label)
        right.addWidget(self.sig_table)
        right.addLayout(sig_btns)
        right_w = QWidget()
        right_w.setLayout(right)

        body = QHBoxLayout()
        body.addWidget(left_w)
        body.addWidget(right_w, 1)

        # -- bottom bar --
        save_btn = QPushButton("Save")
        save_as_btn = QPushButton("Save As...")
        close_btn = QPushButton("Close")
        save_btn.clicked.connect(self._save)
        save_as_btn.clicked.connect(self._save_as)
        close_btn.clicked.connect(self.close)
        bottom = QHBoxLayout()
        self.path_label = QLabel()
        bottom.addWidget(self.path_label, 1)
        bottom.addWidget(save_btn)
        bottom.addWidget(save_as_btn)
        bottom.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addLayout(bottom)

        self._refresh_messages()
        self._update_path_label()

    # -- helpers -------------------------------------------------------
    def _current_message_name(self) -> Optional[str]:
        item = self.msg_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _update_path_label(self) -> None:
        star = " *" if self.db.dirty else ""
        self.path_label.setText((self.db.path or "(unsaved database)") + star)

    def _notify_changed(self) -> None:
        self._update_path_label()
        if self._on_changed:
            self._on_changed()

    def _refresh_messages(self, select: Optional[str] = None) -> None:
        self.msg_list.blockSignals(True)
        self.msg_list.clear()
        for spec in sorted(self.db.list_message_specs(), key=lambda s: s.frame_id):
            item = QListWidgetItem(f"{spec.id_hex}  {spec.name}")
            item.setData(Qt.UserRole, spec.name)
            self.msg_list.addItem(item)
        self.msg_list.blockSignals(False)
        if select:
            for i in range(self.msg_list.count()):
                if self.msg_list.item(i).data(Qt.UserRole) == select:
                    self.msg_list.setCurrentRow(i)
                    break
        elif self.msg_list.count():
            self.msg_list.setCurrentRow(0)
        self._load_signals()

    def _load_signals(self) -> None:
        name = self._current_message_name()
        spec = self.db.get_message_spec(name) if name else None
        self.sig_table.setRowCount(0)
        if not spec:
            self.sig_label.setText("Signals")
            return
        self.sig_label.setText(f"Signals — {spec.name} ({len(spec.signals)})")
        for sig in spec.signals:
            r = self.sig_table.rowCount()
            self.sig_table.insertRow(r)
            cells = [
                sig.name,
                str(sig.start),
                str(sig.length),
                "LE" if sig.byte_order == "little_endian" else "BE",
                "yes" if sig.is_signed else "",
                f"{sig.scale:g}",
                f"{sig.offset:g}",
                sig.unit,
            ]
            for c, text in enumerate(cells):
                self.sig_table.setItem(r, c, QTableWidgetItem(text))

    def _selected_signal_row(self) -> int:
        rows = self.sig_table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    # -- message ops ---------------------------------------------------
    def _new_message(self) -> None:
        dlg = MessagePropsDialog(None, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        spec = dlg.apply_to(MessageSpec(frame_id=0x100, name="NewMessage", length=8))
        try:
            self.db.upsert_message(spec, original_name=None)
        except ValueError as exc:
            QMessageBox.warning(self, "Message", str(exc))
            return
        self._refresh_messages(select=spec.name)
        self._notify_changed()

    def _edit_message(self) -> None:
        name = self._current_message_name()
        if not name:
            return
        spec = self.db.get_message_spec(name)
        dlg = MessagePropsDialog(spec, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        updated = dlg.apply_to(spec)
        try:
            self.db.upsert_message(updated, original_name=name)
        except ValueError as exc:
            QMessageBox.warning(self, "Message", str(exc))
            return
        self._refresh_messages(select=updated.name)
        self._notify_changed()

    def _delete_message(self) -> None:
        name = self._current_message_name()
        if not name:
            return
        if QMessageBox.question(self, "Delete", f"Delete message '{name}'?") != QMessageBox.Yes:
            return
        self.db.remove_message(name)
        self._refresh_messages()
        self._notify_changed()

    # -- signal ops ----------------------------------------------------
    def _add_signal(self) -> None:
        name = self._current_message_name()
        if not name:
            QMessageBox.information(self, "Signal", "Select or create a message first.")
            return
        spec = self.db.get_message_spec(name)
        dlg = SignalEditDialog(None, spec.length, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        new_sig = dlg.result_spec()
        if any(s.name == new_sig.name for s in spec.signals):
            QMessageBox.warning(self, "Signal", f"Signal '{new_sig.name}' already exists.")
            return
        spec.signals.append(new_sig)
        self._commit_message(spec, name)

    def _edit_signal(self) -> None:
        name = self._current_message_name()
        row = self._selected_signal_row()
        if not name or row < 0:
            return
        spec = self.db.get_message_spec(name)
        dlg = SignalEditDialog(spec.signals[row], spec.length, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        spec.signals[row] = dlg.result_spec()
        self._commit_message(spec, name)

    def _delete_signal(self) -> None:
        name = self._current_message_name()
        row = self._selected_signal_row()
        if not name or row < 0:
            return
        spec = self.db.get_message_spec(name)
        del spec.signals[row]
        self._commit_message(spec, name)

    def _commit_message(self, spec: MessageSpec, original_name: str) -> None:
        try:
            self.db.upsert_message(spec, original_name=original_name)
        except (ValueError, Exception) as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Signal", f"Could not apply change: {exc}")
            return
        self._refresh_messages(select=spec.name)
        self._notify_changed()

    # -- save ----------------------------------------------------------
    def _save(self) -> None:
        if not self.db.path:
            self._save_as()
            return
        try:
            self.db.save()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Save", str(exc))
            return
        self._update_path_label()

    def _save_as(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save DBC", "", "DBC files (*.dbc)")
        if not path:
            return
        if not path.lower().endswith(".dbc"):
            path += ".dbc"
        try:
            self.db.save(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Save", str(exc))
            return
        self._notify_changed()

    def closeEvent(self, event):  # noqa: N802
        if self.db.dirty:
            resp = QMessageBox.question(
                self,
                "Unsaved changes",
                "This database has unsaved changes. Save before closing?",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            )
            if resp == QMessageBox.Cancel:
                event.ignore()
                return
            if resp == QMessageBox.Save:
                self._save()
                if self.db.dirty:  # save cancelled/failed
                    event.ignore()
                    return
        super().closeEvent(event)
