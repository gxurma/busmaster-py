"""Thread-safe RX buffering with a Qt signal bridge.

Driver RX threads push frames in at high rates; the GUI drains them in
batches on a timer so the event loop stays responsive. This mirrors
BUSMASTER's ``ManageMsgBuf`` client buffers, but Pythonic.
"""
from __future__ import annotations

import threading
from collections import deque
from typing import Iterable

from .types import CanFrame


class FrameRingBuffer:
    """Bounded, lock-protected FIFO of :class:`CanFrame`."""

    def __init__(self, maxlen: int = 100_000) -> None:
        self._buf: deque[CanFrame] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._dropped = 0

    def push(self, frame: CanFrame) -> None:
        with self._lock:
            if len(self._buf) == self._buf.maxlen:
                self._dropped += 1
            self._buf.append(frame)

    def drain(self, limit: int | None = None) -> list[CanFrame]:
        """Pop up to ``limit`` frames (all if ``None``)."""
        with self._lock:
            if limit is None or limit >= len(self._buf):
                out = list(self._buf)
                self._buf.clear()
                return out
            out = [self._buf.popleft() for _ in range(limit)]
            return out

    def extend(self, frames: Iterable[CanFrame]) -> None:
        with self._lock:
            self._buf.extend(frames)

    @property
    def dropped(self) -> int:
        with self._lock:
            return self._dropped

    def __len__(self) -> int:
        with self._lock:
            return len(self._buf)
