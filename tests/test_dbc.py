"""DBC decode/encode tests (skipped if cantools is unavailable)."""
from __future__ import annotations

import textwrap

import pytest

from busmaster_py.core.types import CanFrame
from busmaster_py.database.dbc import DbcDatabase
from busmaster_py.database.signal_decode import SignalWatch

pytest.importorskip("cantools")

_DBC = textwrap.dedent(
    """\
    VERSION ""
    NS_ :
    BS_:
    BU_: ECU1

    BO_ 256 EngineData: 8 ECU1
     SG_ EngineSpeed : 0|16@1+ (0.25,0) [0|16000] "rpm" ECU1
     SG_ CoolantTemp : 16|8@1+ (1,-40) [-40|215] "degC" ECU1
    """
)


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "test.dbc"
    path.write_text(_DBC, encoding="utf-8")
    database = DbcDatabase()
    database.load(str(path))
    return database


def test_decode(db):
    # EngineSpeed raw 0x1000 (4096) * 0.25 = 1024 rpm; CoolantTemp 0x50 (80) -40 = 40
    frame = CanFrame(can_id=256, data=bytes([0x00, 0x10, 0x50, 0, 0, 0, 0, 0]))
    decoded = db.decode(frame)
    assert decoded is not None
    assert decoded.name == "EngineData"
    values = {s.name: s.value for s in decoded.signals}
    assert values["EngineSpeed"] == 1024
    assert values["CoolantTemp"] == 40


def test_encode_roundtrip(db):
    frame = db.encode("EngineData", {"EngineSpeed": 1024, "CoolantTemp": 40})
    assert frame is not None
    assert frame.can_id == 256
    decoded = db.decode(frame)
    values = {s.name: s.value for s in decoded.signals}
    assert values["EngineSpeed"] == 1024
    assert values["CoolantTemp"] == 40


def test_signal_watch(db):
    watch = SignalWatch(db)
    frame = CanFrame(can_id=256, data=bytes([0x00, 0x10, 0x50, 0, 0, 0, 0, 0]))
    samples = watch.update(frame)
    assert samples
    assert "EngineData.EngineSpeed" in watch.latest
