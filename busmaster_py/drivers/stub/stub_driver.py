"""Simulated CAN driver (BUSMASTER's ``CAN_STUB`` equivalent).

Generates synthetic CAN / CAN FD traffic so the entire application — trace,
DBC decoding, transmit, logging and replay — is fully usable and testable
without any hardware or vendor SDK installed.
"""
from __future__ import annotations

import random
import threading
import time

from ...core.dil import BaseCanDriver
from ...core.types import (
    BusState,
    BusStatus,
    CanFrame,
    CanFrameFlags,
    ChannelConfig,
    FrameDirection,
    FrameType,
    HwInterface,
)


class StubCanDriver(BaseCanDriver):
    name = "Simulator"
    available = True

    #: Representative demo IDs and payload shapes.
    _DEMO_IDS = [0x100, 0x101, 0x120, 0x200, 0x201, 0x3FF, 0x18FEF100]

    def __init__(self, rate_hz: float = 50.0) -> None:
        super().__init__()
        self._rate_hz = rate_hz
        self._thread: threading.Thread | None = None
        self._stop_evt = threading.Event()
        self._interface: HwInterface | None = None
        self._status = BusStatus(state=BusState.OFFLINE)

    def list_interfaces(self) -> list[HwInterface]:
        return [
            HwInterface(self.name, 0, "Simulator Channel 1", "SIM-0001", True),
            HwInterface(self.name, 1, "Simulator Channel 2", "SIM-0002", True),
        ]

    def select_interface(self, interface: HwInterface) -> None:
        self._interface = interface

    def configure_channel(self, config: ChannelConfig) -> None:
        self._config = config

    def start(self) -> None:
        if self._running:
            return
        self._stop_evt.clear()
        self._running = True
        self._status = BusStatus(state=BusState.ACTIVE, message="Simulated bus active")
        self._thread = threading.Thread(target=self._run, name="stub-rx", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread:
            self._thread.join(timeout=1.0)
        self._thread = None
        self._running = False
        self._status = BusStatus(state=BusState.OFFLINE)

    def send(self, frame: CanFrame) -> None:
        # Echo transmitted frames back as Tx entries in the trace.
        echoed = frame.clone()
        echoed.direction = FrameDirection.TX
        echoed.timestamp = time.time()
        self._emit(echoed)

    def get_status(self) -> BusStatus:
        self._status.bus_load_percent = round(random.uniform(5, 40), 1) if self._running else 0.0
        return self._status

    def _run(self) -> None:
        channel = self._interface.index if self._interface else 0
        fd = bool(self._config and self._config.fd_enabled)
        period = 1.0 / max(self._rate_hz, 1.0)
        counter = 0
        while not self._stop_evt.is_set():
            can_id = random.choice(self._DEMO_IDS)
            flags = CanFrameFlags.NONE
            if can_id > 0x7FF:
                flags |= CanFrameFlags.EXTENDED
            length = 8
            if fd and random.random() < 0.3:
                flags |= CanFrameFlags.FD | CanFrameFlags.BRS
                length = random.choice([12, 16, 24, 64])
            data = bytes((counter + i) & 0xFF for i in range(length))
            self._emit(
                CanFrame(
                    can_id=can_id,
                    data=data,
                    channel=channel,
                    flags=flags,
                    direction=FrameDirection.RX,
                    frame_type=FrameType.DATA,
                    timestamp=time.time(),
                )
            )
            counter += 1
            self._stop_evt.wait(period)
