"""Core package: bus-agnostic domain model and engine."""
from .types import (
    BusState,
    BusStatus,
    BusType,
    CanFrame,
    CanFrameFlags,
    ChannelConfig,
    FrameDirection,
    FrameType,
    HwInterface,
)
from .dil import BaseCanDriver, DriverError, DriverNotAvailable
from .driver_manager import (
    DriverManager,
    available_drivers,
    all_driver_names,
    register_driver,
)
from .ringbuffer import FrameRingBuffer

__all__ = [
    "BusState",
    "BusStatus",
    "BusType",
    "CanFrame",
    "CanFrameFlags",
    "ChannelConfig",
    "FrameDirection",
    "FrameType",
    "HwInterface",
    "BaseCanDriver",
    "DriverError",
    "DriverNotAvailable",
    "DriverManager",
    "available_drivers",
    "all_driver_names",
    "register_driver",
    "FrameRingBuffer",
]
