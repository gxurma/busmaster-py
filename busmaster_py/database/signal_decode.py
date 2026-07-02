"""Signal watch model: track latest decoded signal values over time."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..core.types import CanFrame
from .dbc import DbcDatabase


@dataclass(slots=True)
class SignalSample:
    message: str
    signal: str
    value: object
    unit: str
    timestamp: float


@dataclass
class SignalWatch:
    """Maintains the most recent value for every decoded signal.

    When ``selected`` is ``None`` every decoded signal is tracked (the default).
    Once a selection is applied, only the chosen ``"Message.Signal"`` keys are
    tracked and reported.
    """

    db: DbcDatabase
    latest: dict[str, SignalSample] = field(default_factory=dict)
    selected: Optional[set[str]] = None

    def set_selection(self, keys: Optional[set[str]]) -> None:
        """Restrict tracking to ``keys`` (``None`` = watch everything)."""
        self.selected = set(keys) if keys is not None else None
        if self.selected is not None:
            # Drop any cached samples that are no longer selected.
            for key in list(self.latest):
                if key not in self.selected:
                    del self.latest[key]

    def is_selected(self, key: str) -> bool:
        return self.selected is None or key in self.selected

    def update(self, frame: CanFrame) -> list[SignalSample]:
        decoded = self.db.decode(frame)
        if not decoded:
            return []
        samples: list[SignalSample] = []
        for sig in decoded.signals:
            key = f"{decoded.name}.{sig.name}"
            if not self.is_selected(key):
                continue
            sample = SignalSample(
                message=decoded.name,
                signal=sig.name,
                value=sig.value,
                unit=sig.unit,
                timestamp=frame.timestamp,
            )
            self.latest[key] = sample
            samples.append(sample)
        return samples

    def clear(self) -> None:
        self.latest.clear()
