"""Kvaser CANlib driver via ctypes.

Binds to Kvaser's ``canlib`` shared library (``canlib32.dll`` on Windows,
``libcanlib.so`` on Linux). The SDK is loaded lazily at runtime; if it is not
installed, :attr:`available` is ``False`` and the driver is simply hidden in
the UI (like BUSMASTER greying out an unavailable hardware option).

Reference: Kvaser CANlib SDK (canlib.h). No SDK headers are bundled; only the
documented public symbols are used.
"""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import (
    POINTER,
    byref,
    c_int,
    c_long,
    c_uint,
    c_ulong,
    c_void_p,
    create_string_buffer,
)

from ...core.dil import BaseCanDriver, DriverError, DriverNotAvailable
from ...core.types import (
    BusState,
    BusStatus,
    CanFrame,
    CanFrameFlags,
    ChannelConfig,
    FrameDirection,
    FrameType,
    HwInterface,
    length_to_dlc,
)

# --- canlib constants (from canlib.h) --------------------------------
canOPEN_EXCLUSIVE = 0x0008
canOPEN_CAN_FD = 0x0400
canOPEN_ACCEPT_VIRTUAL = 0x0020

canMSG_EXT = 0x0004
canMSG_STD = 0x0002
canMSG_RTR = 0x0001
canMSG_ERROR_FRAME = 0x0020
canFDMSG_FDF = 0x010000   # CAN FD frame
canFDMSG_BRS = 0x020000   # bit-rate switch
canFDMSG_ESI = 0x040000   # error state indicator

canOK = 0
canERR_NOMSG = -2

canCHANNELDATA_CHANNEL_NAME = 13
canCHANNELDATA_CARD_SERIAL_NO = 7
canCHANNELDATA_CHANNEL_CAP = 1

canCHANNEL_CAP_CAN_FD = 0x80000

# Predefined bus params (canlib BAUD_* negative constants)
_BITRATE_CONST = {
    1_000_000: -1,   # canBITRATE_1M
    500_000: -2,     # canBITRATE_500K
    250_000: -3,     # canBITRATE_250K
    125_000: -4,     # canBITRATE_125K
    100_000: -5,     # canBITRATE_100K
    62_500: -6,      # canBITRATE_62K
    50_000: -7,      # canBITRATE_50K
    83_000: -8,      # canBITRATE_83K
    10_000: -9,      # canBITRATE_10K
}
_FD_BITRATE_CONST = {
    500_000: -1000,    # canFD_BITRATE_500K_80P
    1_000_000: -1001,  # canFD_BITRATE_1M_80P
    2_000_000: -1002,  # canFD_BITRATE_2M_80P
    4_000_000: -1003,  # canFD_BITRATE_4M_80P
    8_000_000: -1004,  # canFD_BITRATE_8M_60P
}

_LIB_CANDIDATES = [
    "canlib32.dll",       # Windows
    "libcanlib.so",       # Linux
    "libcanlib.so.1",
]


def _load_library():
    last_err = None
    for name in _LIB_CANDIDATES:
        try:
            return ctypes.CDLL(name)
        except OSError as exc:  # noqa: PERF203
            last_err = exc
    raise DriverNotAvailable(f"Kvaser CANlib not found: {last_err}")


class KvaserCanDriver(BaseCanDriver):
    name = "Kvaser"

    def __init__(self) -> None:
        super().__init__()
        self._lib = None
        self.available = False
        try:
            self._lib = _load_library()
            self._lib.canInitializeLibrary()
            self._setup_prototypes()
            self.available = True
        except DriverNotAvailable:
            self.available = False

        self._handle: int = -1
        self._interface: HwInterface | None = None
        self._thread: threading.Thread | None = None
        self._stop_evt = threading.Event()

    def _setup_prototypes(self) -> None:
        lib = self._lib
        lib.canOpenChannel.restype = c_int
        lib.canOpenChannel.argtypes = [c_int, c_int]
        lib.canGetNumberOfChannels.argtypes = [POINTER(c_int)]
        lib.canGetChannelData.argtypes = [c_int, c_int, c_void_p, ctypes.c_size_t]
        lib.canSetBusParams.argtypes = [c_int, c_long, c_uint, c_uint, c_uint, c_uint, c_uint]
        lib.canSetBusParamsFd.argtypes = [c_int, c_long, c_uint, c_uint, c_uint]
        lib.canBusOn.argtypes = [c_int]
        lib.canBusOff.argtypes = [c_int]
        lib.canClose.argtypes = [c_int]
        lib.canWrite.argtypes = [c_int, c_long, c_void_p, c_uint, c_uint]
        lib.canReadWait.argtypes = [
            c_int, POINTER(c_long), c_void_p, POINTER(c_uint),
            POINTER(c_uint), POINTER(c_ulong), c_ulong,
        ]
        lib.canReadStatus.argtypes = [c_int, POINTER(c_ulong)]

    # -- discovery -----------------------------------------------------
    def list_interfaces(self) -> list[HwInterface]:
        if not self.available:
            return []
        count = c_int(0)
        self._lib.canGetNumberOfChannels(byref(count))
        interfaces: list[HwInterface] = []
        for ch in range(count.value):
            name_buf = create_string_buffer(64)
            self._lib.canGetChannelData(ch, canCHANNELDATA_CHANNEL_NAME, name_buf, 64)
            serial = c_ulong(0)
            self._lib.canGetChannelData(
                ch, canCHANNELDATA_CARD_SERIAL_NO, byref(serial), ctypes.sizeof(serial)
            )
            cap = c_ulong(0)
            self._lib.canGetChannelData(
                ch, canCHANNELDATA_CHANNEL_CAP, byref(cap), ctypes.sizeof(cap)
            )
            interfaces.append(
                HwInterface(
                    driver=self.name,
                    index=ch,
                    name=name_buf.value.decode(errors="replace") or f"Kvaser ch{ch}",
                    serial=str(serial.value),
                    supports_fd=bool(cap.value & canCHANNEL_CAP_CAN_FD),
                )
            )
        return interfaces

    # -- selection -----------------------------------------------------
    def select_interface(self, interface: HwInterface) -> None:
        self._interface = interface

    def deselect(self) -> None:
        if self._handle >= 0:
            self._lib.canClose(self._handle)
            self._handle = -1

    # -- configuration -------------------------------------------------
    def configure_channel(self, config: ChannelConfig) -> None:
        if not self.available:
            raise DriverError("Kvaser CANlib not available")
        self._config = config
        flags = canOPEN_ACCEPT_VIRTUAL
        if config.fd_enabled:
            flags |= canOPEN_CAN_FD
        handle = self._lib.canOpenChannel(config.channel, flags)
        if handle < 0:
            raise DriverError(f"canOpenChannel failed ({handle})")
        self._handle = handle

        freq = _BITRATE_CONST.get(config.bitrate, config.bitrate)
        rc = self._lib.canSetBusParams(handle, freq, 0, 0, 0, 0, 0)
        if rc != canOK:
            raise DriverError(f"canSetBusParams failed ({rc})")
        if config.fd_enabled:
            data_freq = _FD_BITRATE_CONST.get(config.data_bitrate, config.data_bitrate)
            rc = self._lib.canSetBusParamsFd(handle, data_freq, 0, 0, 0)
            if rc != canOK:
                raise DriverError(f"canSetBusParamsFd failed ({rc})")

    # -- run control ---------------------------------------------------
    def start(self) -> None:
        if self._handle < 0:
            raise DriverError("Channel not configured")
        rc = self._lib.canBusOn(self._handle)
        if rc != canOK:
            raise DriverError(f"canBusOn failed ({rc})")
        self._stop_evt.clear()
        self._running = True
        self._thread = threading.Thread(target=self._rx_loop, name="kvaser-rx", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread:
            self._thread.join(timeout=1.0)
        self._thread = None
        if self._handle >= 0:
            self._lib.canBusOff(self._handle)
        self._running = False

    # -- traffic -------------------------------------------------------
    def send(self, frame: CanFrame) -> None:
        if self._handle < 0:
            raise DriverError("Channel not open")
        flags = canMSG_EXT if frame.is_extended else canMSG_STD
        if frame.is_remote:
            flags |= canMSG_RTR
        if frame.is_fd:
            flags |= canFDMSG_FDF
            if frame.flags & CanFrameFlags.BRS:
                flags |= canFDMSG_BRS
        buf = (ctypes.c_ubyte * len(frame.data)).from_buffer_copy(frame.data)
        dlc = length_to_dlc(len(frame.data), frame.is_fd)
        rc = self._lib.canWrite(self._handle, frame.can_id, buf, dlc, flags)
        if rc != canOK:
            raise DriverError(f"canWrite failed ({rc})")

    def _rx_loop(self) -> None:
        lib = self._lib
        handle = self._handle
        channel = self._interface.index if self._interface else 0
        can_id = c_long(0)
        data = (ctypes.c_ubyte * 64)()
        dlc = c_uint(0)
        flags = c_uint(0)
        ts = c_ulong(0)
        while not self._stop_evt.is_set():
            rc = lib.canReadWait(handle, byref(can_id), data, byref(dlc),
                                 byref(flags), byref(ts), 100)
            if rc == canERR_NOMSG:
                continue
            if rc != canOK:
                continue
            fl = flags.value
            cf = CanFrameFlags.NONE
            if fl & canMSG_EXT:
                cf |= CanFrameFlags.EXTENDED
            if fl & canMSG_RTR:
                cf |= CanFrameFlags.REMOTE
            if fl & canFDMSG_FDF:
                cf |= CanFrameFlags.FD
            if fl & canFDMSG_BRS:
                cf |= CanFrameFlags.BRS
            if fl & canFDMSG_ESI:
                cf |= CanFrameFlags.ESI
            is_err = bool(fl & canMSG_ERROR_FRAME)
            if is_err:
                cf |= CanFrameFlags.ERROR_FRAME
            n = min(dlc.value, 64)
            self._emit(
                CanFrame(
                    can_id=can_id.value,
                    data=bytes(data[:n]),
                    channel=channel,
                    flags=cf,
                    direction=FrameDirection.RX,
                    frame_type=FrameType.ERROR if is_err else FrameType.DATA,
                    timestamp=time.time(),
                )
            )

    # -- status --------------------------------------------------------
    def get_status(self) -> BusStatus:
        if not self.available or self._handle < 0:
            return BusStatus(state=BusState.OFFLINE)
        flags = c_ulong(0)
        self._lib.canReadStatus(self._handle, byref(flags))
        state = BusState.ACTIVE
        if flags.value & 0x00000020:      # canSTAT_BUS_OFF
            state = BusState.BUS_OFF
        elif flags.value & 0x00000010:    # canSTAT_ERROR_PASSIVE
            state = BusState.ERROR_PASSIVE
        return BusStatus(state=state)
