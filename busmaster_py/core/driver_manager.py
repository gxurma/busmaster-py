"""Driver discovery, selection and RX fan-out.

Equivalent to BUSMASTER's driver-selection + client registry: it loads the
available driver backends, lets the app pick one, wires the selected
driver's RX callback into a :class:`FrameRingBuffer`, and fans received
frames out to registered client sinks (trace, logger, signal watch...).
"""
from __future__ import annotations

import logging
from typing import Callable, Optional

from .dil import BaseCanDriver, DriverError
from .ringbuffer import FrameRingBuffer
from .types import BusStatus, CanFrame, ChannelConfig, HwInterface

log = logging.getLogger(__name__)

ClientSink = Callable[[CanFrame], None]

# Registry of driver-name -> factory callable.
_REGISTRY: dict[str, Callable[[], BaseCanDriver]] = {}


def register_driver(name: str, factory: Callable[[], BaseCanDriver]) -> None:
    _REGISTRY[name] = factory


def available_drivers() -> list[str]:
    """Return names of drivers whose vendor SDK is loadable on this host."""
    names: list[str] = []
    for name, factory in _REGISTRY.items():
        try:
            drv = factory()
        except Exception:  # noqa: BLE001 - probe only
            continue
        if getattr(drv, "available", True):
            names.append(name)
    return names


def all_driver_names() -> list[str]:
    return list(_REGISTRY)


class DriverManager:
    """Owns the active driver and distributes received frames."""

    def __init__(self, rx_buffer_size: int = 200_000) -> None:
        self._driver: Optional[BaseCanDriver] = None
        self._buffer = FrameRingBuffer(maxlen=rx_buffer_size)
        self._clients: list[ClientSink] = []
        self._config: Optional[ChannelConfig] = None

    # -- clients -------------------------------------------------------
    def add_client(self, sink: ClientSink) -> None:
        if sink not in self._clients:
            self._clients.append(sink)

    def remove_client(self, sink: ClientSink) -> None:
        if sink in self._clients:
            self._clients.remove(sink)

    # -- driver lifecycle ---------------------------------------------
    def load_driver(self, name: str) -> BaseCanDriver:
        factory = _REGISTRY.get(name)
        if factory is None:
            raise DriverError(f"Unknown driver '{name}'")
        driver = factory()
        if not getattr(driver, "available", True):
            raise DriverError(f"Driver '{name}' is not available on this host")
        driver.register_rx_callback(self._buffer.push)
        self._driver = driver
        log.info("Loaded driver %s", name)
        return driver

    @property
    def driver(self) -> Optional[BaseCanDriver]:
        return self._driver

    def list_interfaces(self) -> list[HwInterface]:
        if not self._driver:
            return []
        return self._driver.list_interfaces()

    def connect(self, config: ChannelConfig) -> None:
        if not self._driver:
            raise DriverError("No driver loaded")
        self._driver.select_interface(config.interface)
        self._driver.configure_channel(config)
        self._driver.start()
        self._config = config

    def disconnect(self) -> None:
        if self._driver and self._driver.running:
            self._driver.stop()
            self._driver.deselect()

    def send(self, frame: CanFrame) -> None:
        if not self._driver:
            raise DriverError("No driver loaded")
        self._driver.send(frame)

    def status(self) -> BusStatus:
        if not self._driver:
            return BusStatus()
        return self._driver.get_status()

    # -- RX pump (called from GUI timer) ------------------------------
    def pump(self, limit: int | None = None) -> list[CanFrame]:
        """Drain buffered frames and fan them out to clients."""
        frames = self._buffer.drain(limit)
        if frames:
            for sink in list(self._clients):
                for f in frames:
                    sink(f)
        return frames

    def inject(self, frame: CanFrame) -> None:
        """Inject a frame as if received (used by replay)."""
        self._buffer.push(frame)

    @property
    def buffer(self) -> FrameRingBuffer:
        return self._buffer
