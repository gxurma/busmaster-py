"""DBC database loading and signal decode/encode via ``cantools``.

Wraps ``cantools`` so the rest of the app deals only with :class:`CanFrame`
and plain dicts of signal values. Gracefully degrades if ``cantools`` is not
installed (interpreted views simply stay empty).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

from ..core.types import CanFrame

log = logging.getLogger(__name__)

try:
    import cantools  # type: ignore
    _HAVE_CANTOOLS = True
except Exception:  # noqa: BLE001
    cantools = None  # type: ignore
    _HAVE_CANTOOLS = False


@dataclass(slots=True)
class DecodedSignal:
    name: str
    value: object
    unit: str = ""
    raw: object = None


@dataclass(slots=True)
class DecodedMessage:
    name: str
    signals: list[DecodedSignal]


@dataclass
class SignalSpec:
    """Editable definition of a single signal."""

    name: str
    start: int
    length: int
    byte_order: str = "little_endian"  # or "big_endian"
    is_signed: bool = False
    scale: float = 1.0
    offset: float = 0.0
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    unit: str = ""
    comment: str = ""


@dataclass
class MessageSpec:
    """Editable definition of a single message."""

    frame_id: int
    name: str
    length: int = 8
    is_extended: bool = False
    is_fd: bool = False
    cycle_time: Optional[int] = None
    comment: str = ""
    signals: list[SignalSpec] = field(default_factory=list)

    @property
    def id_hex(self) -> str:
        width = 8 if self.is_extended else 3
        return f"0x{self.frame_id:0{width}X}"



class DbcDatabase:
    """A loaded set of CAN message/signal definitions."""

    def __init__(self) -> None:
        self._db = None
        self.path: Optional[str] = None
        self._dirty = False

    @property
    def available(self) -> bool:
        return _HAVE_CANTOOLS

    @property
    def loaded(self) -> bool:
        return self._db is not None

    def load(self, path: str) -> None:
        if not _HAVE_CANTOOLS:
            raise RuntimeError(
                "cantools is not installed; run 'pip install cantools' for DBC support"
            )
        self._db = cantools.database.load_file(path)
        self.path = path
        self._dirty = False
        log.info("Loaded DBC %s (%d messages)", path, len(self._db.messages))

    def message_names(self) -> list[str]:
        if not self._db:
            return []
        return [m.name for m in self._db.messages]

    def get_message_name(self, frame: CanFrame) -> Optional[str]:
        msg = self._lookup(frame)
        return msg.name if msg else None

    def _lookup(self, frame: CanFrame):
        if not self._db:
            return None
        try:
            return self._db.get_message_by_frame_id(frame.can_id)
        except KeyError:
            return None

    def decode(self, frame: CanFrame) -> Optional[DecodedMessage]:
        msg = self._lookup(frame)
        if not msg:
            return None
        try:
            decoded = msg.decode(frame.data, decode_choices=True, allow_truncated=True)
        except Exception:  # noqa: BLE001
            return None
        signals: list[DecodedSignal] = []
        for sig in msg.signals:
            if sig.name not in decoded:
                continue
            signals.append(
                DecodedSignal(name=sig.name, value=decoded[sig.name], unit=sig.unit or "")
            )
        return DecodedMessage(name=msg.name, signals=signals)

    def encode(self, message_name: str, values: dict) -> Optional[CanFrame]:
        if not self._db:
            return None
        msg = self._db.get_message_by_name(message_name)
        data = msg.encode(values, strict=False)
        from ..core.types import CanFrameFlags

        flags = CanFrameFlags.NONE
        if getattr(msg, "is_extended_frame", False):
            flags |= CanFrameFlags.EXTENDED
        if getattr(msg, "is_fd", False):
            flags |= CanFrameFlags.FD
        return CanFrame(can_id=msg.frame_id, data=bytes(data), flags=flags)

    # -- editing -------------------------------------------------------
    @property
    def dirty(self) -> bool:
        return getattr(self, "_dirty", False)

    def _mark_dirty(self) -> None:
        self._dirty = True

    def new_database(self) -> None:
        """Start a fresh, empty database (for creating a DBC from scratch)."""
        if not _HAVE_CANTOOLS:
            raise RuntimeError(
                "cantools is not installed; run 'pip install cantools' for DBC support"
            )
        self._db = cantools.database.Database()
        self.path = None
        self._dirty = False

    def list_message_specs(self) -> list[MessageSpec]:
        if not self._db:
            return []
        return [self._msg_to_spec(m) for m in self._db.messages]

    def get_message_spec(self, name: str) -> Optional[MessageSpec]:
        if not self._db:
            return None
        try:
            return self._msg_to_spec(self._db.get_message_by_name(name))
        except KeyError:
            return None

    @staticmethod
    def _sig_to_spec(sig) -> SignalSpec:
        return SignalSpec(
            name=sig.name,
            start=sig.start,
            length=sig.length,
            byte_order=sig.byte_order,
            is_signed=bool(sig.is_signed),
            scale=float(sig.scale) if sig.scale is not None else 1.0,
            offset=float(sig.offset) if sig.offset is not None else 0.0,
            minimum=sig.minimum,
            maximum=sig.maximum,
            unit=sig.unit or "",
            comment=sig.comment or "",
        )

    def _msg_to_spec(self, msg) -> MessageSpec:
        return MessageSpec(
            frame_id=msg.frame_id,
            name=msg.name,
            length=msg.length,
            is_extended=bool(getattr(msg, "is_extended_frame", False)),
            is_fd=bool(getattr(msg, "is_fd", False)),
            cycle_time=getattr(msg, "cycle_time", None),
            comment=msg.comment or "",
            signals=[self._sig_to_spec(s) for s in msg.signals],
        )

    @staticmethod
    def _spec_to_signal(spec: SignalSpec):
        from cantools.database.conversion import BaseConversion

        conv = BaseConversion.factory(scale=spec.scale, offset=spec.offset)
        return cantools.database.can.Signal(
            name=spec.name,
            start=spec.start,
            length=spec.length,
            byte_order=spec.byte_order,
            is_signed=spec.is_signed,
            conversion=conv,
            minimum=spec.minimum,
            maximum=spec.maximum,
            unit=spec.unit or None,
            comment=spec.comment or None,
        )

    def _spec_to_message(self, spec: MessageSpec):
        signals = [self._spec_to_signal(s) for s in spec.signals]
        return cantools.database.can.Message(
            frame_id=spec.frame_id,
            name=spec.name,
            length=spec.length,
            signals=signals,
            is_extended_frame=spec.is_extended,
            is_fd=spec.is_fd,
            cycle_time=spec.cycle_time,
            comment=spec.comment or None,
            strict=False,
        )

    def upsert_message(self, spec: MessageSpec, original_name: Optional[str] = None) -> None:
        """Add a new message or replace an existing one.

        ``original_name`` is the message's previous name when renaming/editing;
        pass ``None`` to add a brand-new message.
        """
        if not _HAVE_CANTOOLS:
            raise RuntimeError("cantools is not installed")
        if self._db is None:
            self.new_database()

        # ``target`` is the existing message we're replacing (None when adding).
        target = original_name
        # Duplicate-name / duplicate-id guard (ignoring the message being edited).
        for m in self._db.messages:
            if m.name == target:
                continue
            if m.name == spec.name:
                raise ValueError(f"A message named '{spec.name}' already exists")
            if m.frame_id == spec.frame_id:
                raise ValueError(f"Frame id {spec.id_hex} is already used by '{m.name}'")

        new_msg = self._spec_to_message(spec)
        for i, m in enumerate(self._db.messages):
            if m.name == target:
                self._db.messages[i] = new_msg
                break
        else:
            self._db.messages.append(new_msg)
        self._db.refresh()
        self._mark_dirty()

    def remove_message(self, name: str) -> None:
        if not self._db:
            return
        self._db.messages[:] = [m for m in self._db.messages if m.name != name]
        self._db.refresh()
        self._mark_dirty()

    def save(self, path: Optional[str] = None) -> str:
        """Write the database back to a ``.dbc`` file."""
        if not self._db:
            raise RuntimeError("No database loaded")
        target = path or self.path
        if not target:
            raise ValueError("No file path specified for save")
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(self._db.as_dbc_string())
        self.path = target
        self._dirty = False
        log.info("Saved DBC %s (%d messages)", target, len(self._db.messages))
        return target
