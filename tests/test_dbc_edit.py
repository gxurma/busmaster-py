"""DBC editing tests (skipped if cantools is unavailable)."""
from __future__ import annotations

import pytest

from busmaster_py.core.types import CanFrame
from busmaster_py.database.dbc import DbcDatabase, MessageSpec, SignalSpec

pytest.importorskip("cantools")


def _make_db() -> DbcDatabase:
    db = DbcDatabase()
    db.new_database()
    msg = MessageSpec(frame_id=0x120, name="Engine", length=8)
    msg.signals.append(SignalSpec(name="RPM", start=0, length=16, scale=0.25, unit="rpm"))
    msg.signals.append(SignalSpec(name="Temp", start=16, length=8, offset=-40, unit="degC"))
    db.upsert_message(msg)
    return db


def test_add_and_decode():
    db = _make_db()
    assert db.dirty
    names = [m.name for m in db.list_message_specs()]
    assert names == ["Engine"]
    frame = CanFrame(can_id=0x120, data=bytes([0x00, 0x10, 0x50, 0, 0, 0, 0, 0]))
    decoded = db.decode(frame)
    values = {s.name: s.value for s in decoded.signals}
    assert values["RPM"] == 1024.0
    assert values["Temp"] == 40


def test_rename_message():
    db = _make_db()
    spec = db.get_message_spec("Engine")
    spec.name = "EngineData"
    db.upsert_message(spec, original_name="Engine")
    assert [m.name for m in db.list_message_specs()] == ["EngineData"]


def test_duplicate_guards():
    db = _make_db()
    with pytest.raises(ValueError):
        db.upsert_message(MessageSpec(frame_id=0x555, name="Engine", length=8))
    with pytest.raises(ValueError):
        db.upsert_message(MessageSpec(frame_id=0x120, name="Other", length=8))


def test_edit_and_delete_signal():
    db = _make_db()
    spec = db.get_message_spec("Engine")
    spec.signals[0].scale = 0.5
    db.upsert_message(spec, original_name="Engine")
    frame = CanFrame(can_id=0x120, data=bytes([0x00, 0x10, 0, 0, 0, 0, 0, 0]))
    assert db.decode(frame).signals[0].value == 2048.0

    spec = db.get_message_spec("Engine")
    del spec.signals[1]
    db.upsert_message(spec, original_name="Engine")
    assert len(db.get_message_spec("Engine").signals) == 1


def test_save_roundtrip(tmp_path):
    db = _make_db()
    path = tmp_path / "edited.dbc"
    db.save(str(path))
    assert not db.dirty
    reloaded = DbcDatabase()
    reloaded.load(str(path))
    assert [m.name for m in reloaded.list_message_specs()] == ["Engine"]
