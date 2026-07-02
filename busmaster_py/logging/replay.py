"""Replay of logged traffic.

Reads a previously recorded log (BUSMASTER text / CSV / ASC) and re-emits the
frames on their original relative timing (with an adjustable speed factor),
either injected into the trace or transmitted on the active channel.
"""
from __future__ import annotations

import csv
import logging
import os
import re
import threading
import time
from typing import Callable, Iterable

from ..core.types import CanFrame, CanFrameFlags, FrameDirection

log = logging.getLogger(__name__)

FrameSink = Callable[[CanFrame], None]


def _parse_hex_bytes(text: str) -> bytes:
    parts = [p for p in re.split(r"[\s]+", text.strip()) if p]
    try:
        return bytes(int(p, 16) for p in parts)
    except ValueError:
        return b""


def load_log(path: str) -> list[tuple[float, CanFrame]]:
    """Return a list of (relative_timestamp, frame) parsed from a log file."""
    ext = os.path.splitext(path)[1].lstrip(".").lower()
    if ext == "csv":
        return _load_csv(path)
    if ext == "asc":
        return _load_asc(path)
    return _load_busmaster(path)


def _load_csv(path: str) -> list[tuple[float, CanFrame]]:
    out: list[tuple[float, CanFrame]] = []
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            try:
                ts = float(row["timestamp"])
                can_id = int(str(row["id"]).replace("0x", ""), 16)
            except (KeyError, ValueError):
                continue
            flags = CanFrameFlags.NONE
            if str(row.get("type", "")).upper() == "FD":
                flags |= CanFrameFlags.FD
            if can_id > 0x7FF:
                flags |= CanFrameFlags.EXTENDED
            direction = (
                FrameDirection.TX if str(row.get("dir", "Rx")) == "Tx" else FrameDirection.RX
            )
            out.append(
                (ts, CanFrame(can_id=can_id, data=_parse_hex_bytes(row.get("data", "")),
                              channel=int(row.get("channel", 0) or 0), flags=flags,
                              direction=direction))
            )
    return out


def _load_busmaster(path: str) -> list[tuple[float, CanFrame]]:
    out: list[tuple[float, CanFrame]] = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("*") or not line.strip():
                continue
            parts = line.split()
            if len(parts) < 6:
                continue
            try:
                ts = float(parts[0])
                direction = FrameDirection.TX if parts[1] == "Tx" else FrameDirection.RX
                channel = int(parts[2])
                can_id = int(parts[3], 16)
                ext = parts[4].lower() == "x"
                dlc = int(parts[5])
            except ValueError:
                continue
            data = _parse_hex_bytes(" ".join(parts[6:6 + dlc]))
            flags = CanFrameFlags.EXTENDED if ext else CanFrameFlags.NONE
            out.append((ts, CanFrame(can_id=can_id, data=data, channel=channel,
                                     flags=flags, direction=direction)))
    return out


def _load_asc(path: str) -> list[tuple[float, CanFrame]]:
    out: list[tuple[float, CanFrame]] = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) < 6 or not parts[0][0].isdigit():
                continue
            try:
                ts = float(parts[0])
                id_field = parts[2]
                ext = id_field.endswith("x")
                can_id = int(id_field.rstrip("x"), 16)
                dlc = int(parts[5])
            except ValueError:
                continue
            data = _parse_hex_bytes(" ".join(parts[6:6 + dlc]))
            flags = CanFrameFlags.EXTENDED if ext else CanFrameFlags.NONE
            out.append((ts, CanFrame(can_id=can_id, data=data, flags=flags)))
    return out


class ReplayPlayer:
    """Plays back loaded frames on a background thread with timing."""

    def __init__(self, sink: FrameSink) -> None:
        self._sink = sink
        self._thread: threading.Thread | None = None
        self._stop_evt = threading.Event()
        self._speed = 1.0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def play(self, frames: Iterable[tuple[float, CanFrame]], speed: float = 1.0) -> None:
        self.stop()
        self._speed = max(speed, 0.01)
        self._stop_evt.clear()
        seq = list(frames)
        self._thread = threading.Thread(
            target=self._run, args=(seq,), name="replay", daemon=True
        )
        self._thread.start()

    def _run(self, seq: list[tuple[float, CanFrame]]) -> None:
        if not seq:
            return
        base_ts = seq[0][0]
        wall_start = time.time()
        for rel, frame in seq:
            if self._stop_evt.is_set():
                break
            target = (rel - base_ts) / self._speed
            while True:
                elapsed = time.time() - wall_start
                if elapsed >= target or self._stop_evt.is_set():
                    break
                time.sleep(min(0.005, target - elapsed))
            emitted = frame.clone()
            emitted.timestamp = time.time()
            self._sink(emitted)

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread:
            self._thread.join(timeout=1.0)
        self._thread = None
