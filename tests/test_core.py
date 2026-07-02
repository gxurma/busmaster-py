"""Hardware-independent tests: frame model, driver manager, logging, replay."""
from __future__ import annotations

import time

from busmaster_py.core.types import (
    CanFrame,
    CanFrameFlags,
    ChannelConfig,
    FrameDirection,
    length_to_dlc,
)
from busmaster_py.core.driver_manager import DriverManager, register_driver
from busmaster_py.drivers.stub.stub_driver import StubCanDriver
from busmaster_py.logging.logger import LogFormat, TraceLogger
from busmaster_py.logging.replay import load_log


def test_frame_properties():
    f = CanFrame(can_id=0x123, data=bytes(range(8)), flags=CanFrameFlags.NONE)
    assert f.dlc == 8
    assert f.id_hex == "0x123"
    assert f.data_hex == "00 01 02 03 04 05 06 07"
    assert not f.is_extended


def test_extended_and_fd_flags():
    f = CanFrame(
        can_id=0x18FEF100,
        data=bytes(12),
        flags=CanFrameFlags.EXTENDED | CanFrameFlags.FD | CanFrameFlags.BRS,
    )
    assert f.is_extended
    assert f.is_fd
    assert f.id_hex == "0x18FEF100"
    assert f.dlc == 9  # 12 bytes -> DLC 9 in CAN FD


def test_fd_dlc_table():
    assert length_to_dlc(8, fd=False) == 8
    assert length_to_dlc(20, fd=False) == 8  # classic caps at 8
    assert length_to_dlc(64, fd=True) == 15
    assert length_to_dlc(48, fd=True) == 14


def test_driver_manager_fanout():
    register_driver(StubCanDriver.name, StubCanDriver)
    mgr = DriverManager()
    received: list[CanFrame] = []
    mgr.add_client(received.append)
    driver = mgr.load_driver(StubCanDriver.name)
    iface = driver.list_interfaces()[0]
    mgr.connect(ChannelConfig(interface=iface))
    time.sleep(0.3)
    mgr.disconnect()
    mgr.pump()
    assert received, "simulator produced no frames"
    assert all(isinstance(f, CanFrame) for f in received)


def test_stub_send_echo():
    driver = StubCanDriver()
    echoed: list[CanFrame] = []
    driver.register_rx_callback(echoed.append)
    driver.send(CanFrame(can_id=0x200, data=b"\x01\x02"))
    assert echoed and echoed[0].direction is FrameDirection.TX


def test_log_roundtrip_csv(tmp_path):
    path = tmp_path / "trace.csv"
    logger = TraceLogger()
    logger.start(str(path), LogFormat.CSV)
    base = time.time()
    for i in range(5):
        logger.log_frame(
            CanFrame(can_id=0x100 + i, data=bytes([i] * 8), timestamp=base + i * 0.01)
        )
    logger.stop()

    frames = load_log(str(path))
    assert len(frames) == 5
    assert frames[0][1].can_id == 0x100
    assert frames[4][1].can_id == 0x104


def test_log_roundtrip_busmaster(tmp_path):
    path = tmp_path / "trace.log"
    logger = TraceLogger()
    logger.start(str(path), LogFormat.BUSMASTER)
    base = time.time()
    logger.log_frame(CanFrame(can_id=0x1AB, data=bytes([0xDE, 0xAD]), timestamp=base))
    logger.stop()

    frames = load_log(str(path))
    assert len(frames) == 1
    assert frames[0][1].can_id == 0x1AB
    assert frames[0][1].data == bytes([0xDE, 0xAD])
