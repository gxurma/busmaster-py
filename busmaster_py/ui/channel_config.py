"""Channel configuration dialog: hardware select + bitrate + CAN FD."""
from __future__ import annotations

from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
)

from ..core.types import BusType, ChannelConfig, HwInterface

_BITRATES = [1_000_000, 500_000, 250_000, 125_000, 100_000, 50_000, 20_000, 10_000]
_DATA_BITRATES = [8_000_000, 5_000_000, 4_000_000, 2_000_000, 1_000_000, 500_000]


class ChannelConfigDialog(QDialog):
    def __init__(self, interfaces: list[HwInterface], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Channel Configuration")
        self._interfaces = interfaces

        self.iface_combo = QComboBox()
        for iface in interfaces:
            label = f"{iface.name}"
            if iface.serial:
                label += f"  (SN {iface.serial})"
            self.iface_combo.addItem(label, iface)
        if not interfaces:
            self.iface_combo.addItem("No hardware channels found", None)

        self.bitrate_combo = QComboBox()
        for b in _BITRATES:
            self.bitrate_combo.addItem(f"{b // 1000} kbit/s", b)
        self.bitrate_combo.setCurrentIndex(1)

        self.fd_check = QCheckBox("Enable CAN FD")
        self.data_combo = QComboBox()
        for b in _DATA_BITRATES:
            self.data_combo.addItem(f"{b // 1000} kbit/s", b)
        self.data_combo.setCurrentIndex(3)
        self.data_combo.setEnabled(False)
        self.fd_check.toggled.connect(self.data_combo.setEnabled)

        self.listen_check = QCheckBox("Listen-only (silent)")

        form = QFormLayout(self)
        form.addRow(QLabel("Hardware channel:"), self.iface_combo)
        form.addRow(QLabel("Arbitration bit rate:"), self.bitrate_combo)
        form.addRow(self.fd_check)
        form.addRow(QLabel("Data bit rate (FD):"), self.data_combo)
        form.addRow(self.listen_check)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def apply_defaults(self, bitrate: int, fd: bool, data_bitrate: int, listen: bool) -> None:
        idx = self.bitrate_combo.findData(bitrate)
        if idx >= 0:
            self.bitrate_combo.setCurrentIndex(idx)
        self.fd_check.setChecked(fd)
        didx = self.data_combo.findData(data_bitrate)
        if didx >= 0:
            self.data_combo.setCurrentIndex(didx)
        self.listen_check.setChecked(listen)

    def result_config(self) -> ChannelConfig | None:
        iface = self.iface_combo.currentData()
        if iface is None:
            return None
        fd = self.fd_check.isChecked()
        return ChannelConfig(
            interface=iface,
            bus_type=BusType.CAN_FD if fd else BusType.CAN,
            bitrate=self.bitrate_combo.currentData(),
            data_bitrate=self.data_combo.currentData(),
            fd_enabled=fd,
            listen_only=self.listen_check.isChecked(),
        )
