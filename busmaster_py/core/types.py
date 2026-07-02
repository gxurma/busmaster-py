"""Bus-agnostic domain model for BUSMASTER-Py.

Mirrors the essential structures from BUSMASTER's ``Struct_CAN_.h`` /
``DataTypes`` layer, condensed into plain Python dataclasses so the rest of
the application (UI, logging, DBC decoding) never touches vendor SDK types.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum, IntFlag, auto


class BusType(Enum):
    """Supported physical buses. Phase 1 implements CAN / CAN FD only."""

    CAN = "CAN"
    CAN_FD = "CAN_FD"


class FrameDirection(Enum):
    RX = "Rx"
    TX = "Tx"


class FrameType(Enum):
    DATA = "Data"
    REMOTE = "Remote"
    ERROR = "Error"
    STATUS = "Status"


class CanFrameFlags(IntFlag):
    """Bit flags describing a single CAN/CAN FD frame."""

    NONE = 0
    EXTENDED = auto()      # 29-bit identifier
    REMOTE = auto()        # RTR frame
    FD = auto()            # CAN FD frame
    BRS = auto()           # Bit-rate switch (FD)
    ESI = auto()           # Error state indicator (FD)
    ERROR_FRAME = auto()   # Bus error frame


# CAN FD valid DLC -> payload length table.
FD_DLC_TO_LEN = {
    0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8,
    9: 12, 10: 16, 11: 20, 12: 24, 13: 32, 14: 48, 15: 64,
}
FD_LEN_TO_DLC = {v: k for k, v in reversed(list(FD_DLC_TO_LEN.items()))}


def length_to_dlc(length: int, fd: bool) -> int:
    if not fd:
        return min(length, 8)
    for l in sorted(FD_LEN_TO_DLC):
        if length <= l:
            return FD_LEN_TO_DLC[l]
    return 15


@dataclass(slots=True)
class CanFrame:
    """A single CAN or CAN FD frame flowing through the system."""

    can_id: int
    data: bytes = b""
    channel: int = 0
    flags: CanFrameFlags = CanFrameFlags.NONE
    direction: FrameDirection = FrameDirection.RX
    frame_type: FrameType = FrameType.DATA
    timestamp: float = field(default_factory=time.time)

    @property
    def is_extended(self) -> bool:
        return bool(self.flags & CanFrameFlags.EXTENDED)

    @property
    def is_remote(self) -> bool:
        return bool(self.flags & CanFrameFlags.REMOTE)

    @property
    def is_fd(self) -> bool:
        return bool(self.flags & CanFrameFlags.FD)

    @property
    def is_error(self) -> bool:
        return bool(self.flags & CanFrameFlags.ERROR_FRAME)

    @property
    def dlc(self) -> int:
        return length_to_dlc(len(self.data), self.is_fd)

    @property
    def id_hex(self) -> str:
        width = 8 if self.is_extended else 3
        return f"0x{self.can_id:0{width}X}"

    @property
    def data_hex(self) -> str:
        return " ".join(f"{b:02X}" for b in self.data)

    def clone(self) -> "CanFrame":
        return CanFrame(
            can_id=self.can_id,
            data=bytes(self.data),
            channel=self.channel,
            flags=self.flags,
            direction=self.direction,
            frame_type=self.frame_type,
            timestamp=self.timestamp,
        )


@dataclass(slots=True)
class HwInterface:
    """Describes one selectable hardware channel from a driver."""

    driver: str
    index: int
    name: str
    serial: str = ""
    supports_fd: bool = False

    @property
    def uid(self) -> str:
        return f"{self.driver}:{self.index}"


@dataclass(slots=True)
class ChannelConfig:
    """Per-channel configuration applied before going on-bus."""

    interface: HwInterface
    bus_type: BusType = BusType.CAN
    bitrate: int = 500_000          # arbitration / nominal bit rate
    data_bitrate: int = 2_000_000   # CAN FD data-phase bit rate
    fd_enabled: bool = False
    listen_only: bool = False
    ack_enabled: bool = True

    @property
    def channel(self) -> int:
        return self.interface.index


class BusState(Enum):
    OFFLINE = "Offline"
    ACTIVE = "Active"
    ERROR_ACTIVE = "Error-Active"
    ERROR_PASSIVE = "Error-Passive"
    BUS_OFF = "Bus-Off"


@dataclass(slots=True)
class BusStatus:
    state: BusState = BusState.OFFLINE
    tx_error_counter: int = 0
    rx_error_counter: int = 0
    bus_load_percent: float = 0.0
    message: str = ""
