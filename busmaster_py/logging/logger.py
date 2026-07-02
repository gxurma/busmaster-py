"""Trace logging to file.

Supports a BUSMASTER-style text log, CSV, and Vector ASC. BLF is offered when
``python-can`` is installed. Writers are simple, streaming, and thread-safe.

Optional size-based rotation: when ``max_size_bytes`` is set, the logger
automatically closes the current file and starts a new one with an
auto-incrementing numeric suffix once the size limit is reached.
"""
from __future__ import annotations

import csv
import logging
import os
import threading
import time
from enum import Enum
from typing import Optional, TextIO

from ..core.types import CanFrame, FrameDirection

log = logging.getLogger(__name__)


class LogFormat(Enum):
    BUSMASTER = "log"
    CSV = "csv"
    ASC = "asc"
    BLF = "blf"


def numbered_path(path: str, index: int) -> str:
    """Return ``path`` with a zero-padded numeric suffix inserted before the ext.

    ``trace.csv`` with index 2 -> ``trace_002.csv``.
    """
    root, ext = os.path.splitext(path)
    return f"{root}_{index:03d}{ext}"


class TraceLogger:
    """Streams received/transmitted frames to a file, with optional rotation."""

    def __init__(self) -> None:
        self._fh: Optional[TextIO] = None
        self._csv = None
        self._fmt: Optional[LogFormat] = None
        self._lock = threading.Lock()
        self._start_ts = 0.0
        self._blf_writer = None
        self._count = 0
        # Rotation state.
        self._base_path: str = ""
        self._max_size = 0
        self._file_index = 0
        self._current_path: str = ""

    @property
    def active(self) -> bool:
        return self._fmt is not None

    @property
    def count(self) -> int:
        return self._count

    @property
    def current_path(self) -> str:
        return self._current_path

    @property
    def file_index(self) -> int:
        return self._file_index

    def start(
        self,
        path: str,
        fmt: LogFormat | None = None,
        max_size_bytes: int = 0,
    ) -> None:
        """Begin logging.

        ``max_size_bytes`` > 0 enables rotation: once a file reaches the limit,
        a new file with an incremented numeric suffix is opened automatically.
        """
        with self._lock:
            if self._fmt is not None:
                raise RuntimeError("Logger already active")
            if fmt is None:
                ext = os.path.splitext(path)[1].lstrip(".").lower()
                fmt = LogFormat(ext) if ext in {f.value for f in LogFormat} else LogFormat.CSV
            self._fmt = fmt
            self._base_path = path
            self._max_size = max(0, int(max_size_bytes))
            self._file_index = 1 if self._max_size > 0 else 0
            self._count = 0
            # Anchor the time base once so timestamps stay continuous across
            # rotated files rather than resetting at each file boundary.
            self._start_ts = time.time()
            self._open_current()

    def _open_current(self) -> None:
        """Open the current rotation target file and write any header."""
        fmt = self._fmt
        assert fmt is not None
        if self._max_size > 0:
            path = numbered_path(self._base_path, self._file_index)
        else:
            path = self._base_path
        self._current_path = path

        if fmt is LogFormat.BLF:
            try:
                import can  # type: ignore

                self._blf_writer = can.BLFWriter(path)
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(f"BLF logging needs python-can: {exc}") from exc
            return

        self._fh = open(path, "w", newline="", encoding="utf-8")
        if fmt is LogFormat.CSV:
            self._csv = csv.writer(self._fh)
            self._csv.writerow(
                ["timestamp", "channel", "dir", "id", "type", "dlc", "data"]
            )
        elif fmt is LogFormat.BUSMASTER:
            self._write_busmaster_header()
        elif fmt is LogFormat.ASC:
            self._fh.write(f"date {time.ctime()}\n")
            self._fh.write("base hex  timestamps absolute\n")
            self._fh.write("no internal events logged\n")

    def _write_busmaster_header(self) -> None:
        assert self._fh
        self._fh.write("***BUSMASTER Ver (Py) Log***\n")
        self._fh.write(f"***START DATE AND TIME {time.ctime()}***\n")
        self._fh.write("***HEX***\n")
        self._fh.write("***CAN***\n")
        self._fh.write("***<Time><Tx/Rx><Channel><CAN ID><Type><DLC><DataBytes>***\n")

    def _current_size(self) -> int:
        if self._fh is not None:
            try:
                return self._fh.tell()
            except (OSError, ValueError):
                return 0
        if self._blf_writer is not None:
            try:
                return os.path.getsize(self._current_path)
            except OSError:
                return 0
        return 0

    def _close_current(self) -> None:
        if self._blf_writer is not None:
            self._blf_writer.stop()
            self._blf_writer = None
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        self._csv = None

    def _maybe_rotate(self) -> None:
        if self._max_size <= 0:
            return
        if self._current_size() >= self._max_size:
            self._close_current()
            self._file_index += 1
            self._open_current()

    def log_frame(self, frame: CanFrame) -> None:
        with self._lock:
            if self._fmt is None:
                return
            rel = frame.timestamp - self._start_ts
            direction = "Tx" if frame.direction is FrameDirection.TX else "Rx"
            if self._fmt is LogFormat.BLF:
                self._log_blf(frame)
            elif self._fmt is LogFormat.CSV and self._csv:
                self._csv.writerow(
                    [f"{rel:.6f}", frame.channel, direction, frame.id_hex,
                     "FD" if frame.is_fd else "STD", frame.dlc, frame.data_hex]
                )
            elif self._fmt is LogFormat.BUSMASTER and self._fh:
                self._fh.write(
                    f"{rel:11.4f} {direction} {frame.channel} {frame.can_id:X} "
                    f"{'x' if frame.is_extended else 's'} {frame.dlc} {frame.data_hex}\n"
                )
            elif self._fmt is LogFormat.ASC and self._fh:
                self._fh.write(
                    f"{rel:.6f} {frame.channel + 1} {frame.can_id:X}"
                    f"{'x' if frame.is_extended else ''} {direction} d {frame.dlc} "
                    f"{frame.data_hex}\n"
                )
            self._count += 1
            self._maybe_rotate()

    def _log_blf(self, frame: CanFrame) -> None:
        import can  # type: ignore

        msg = can.Message(
            timestamp=frame.timestamp,
            arbitration_id=frame.can_id,
            is_extended_id=frame.is_extended,
            is_remote_frame=frame.is_remote,
            is_fd=frame.is_fd,
            bitrate_switch=bool(frame.flags & frame.flags.BRS),
            channel=frame.channel,
            data=frame.data,
        )
        self._blf_writer.on_message_received(msg)

    def stop(self) -> None:
        with self._lock:
            self._close_current()
            self._fmt = None
            self._max_size = 0
            self._file_index = 0

