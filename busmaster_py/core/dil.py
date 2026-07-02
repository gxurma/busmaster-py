"""Driver Interface Layer (DIL).

``BaseCanDriver`` is the Pythonic contract every vendor driver implements.
It condenses BUSMASTER's DIL C API (``CAN_ListHwInterfaces``,
``CAN_SelectHwInterface``, ``CAN_StartHardware``, ``CAN_SendMsg``,
``CAN_RegisterClient``, ``CAN_GetBusConfigInfo`` ...) into a small, uniform
surface. Concrete drivers are discovered through a registry so new vendors
drop in the way BUSMASTER loaded driver DLLs.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Optional

from .types import BusStatus, CanFrame, ChannelConfig, HwInterface

RxCallback = Callable[[CanFrame], None]


class DriverError(Exception):
    """Raised for any driver / vendor-SDK failure."""


class DriverNotAvailable(DriverError):
    """Raised when the vendor SDK/library cannot be loaded on this host."""


class BaseCanDriver(ABC):
    """Abstract base every CAN driver implements.

    Lifecycle::

        list_interfaces() -> select_interface() -> configure_channel()
        -> start() -> send()/rx callbacks -> stop() -> deselect()
    """

    #: Unique, human-readable driver key used in the registry / UI.
    name: str = "base"
    #: Whether this driver can be loaded on the current host at all.
    available: bool = True

    def __init__(self) -> None:
        self._rx_callback: Optional[RxCallback] = None
        self._config: Optional[ChannelConfig] = None
        self._running = False

    # -- discovery -----------------------------------------------------
    @abstractmethod
    def list_interfaces(self) -> list[HwInterface]:
        """Enumerate selectable hardware channels."""

    # -- selection -----------------------------------------------------
    @abstractmethod
    def select_interface(self, interface: HwInterface) -> None:
        """Reserve/open the given hardware channel."""

    def deselect(self) -> None:
        """Release the selected interface (default: no-op)."""

    # -- configuration -------------------------------------------------
    @abstractmethod
    def configure_channel(self, config: ChannelConfig) -> None:
        """Apply bit timing / FD / mode before going on bus."""
        self._config = config

    # -- run control ---------------------------------------------------
    @abstractmethod
    def start(self) -> None:
        """Go on bus and begin the RX loop."""

    @abstractmethod
    def stop(self) -> None:
        """Go off bus and stop the RX loop."""

    # -- traffic -------------------------------------------------------
    @abstractmethod
    def send(self, frame: CanFrame) -> None:
        """Transmit a single frame."""

    def register_rx_callback(self, callback: RxCallback) -> None:
        """Register the sink that receives frames from the driver thread."""
        self._rx_callback = callback

    def _emit(self, frame: CanFrame) -> None:
        """Helper for subclasses' RX threads to push a frame upstream."""
        cb = self._rx_callback
        if cb is not None:
            cb(frame)

    # -- status --------------------------------------------------------
    @abstractmethod
    def get_status(self) -> BusStatus:
        """Return current bus status / error counters."""

    @property
    def running(self) -> bool:
        return self._running
