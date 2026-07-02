"""Driver backends and registration.

Importing this package registers all available drivers with the core
registry. Vendor drivers self-report availability based on whether their SDK
can be loaded, so unavailable ones are simply hidden.
"""
from __future__ import annotations

from ..core.driver_manager import register_driver
from .stub.stub_driver import StubCanDriver
from .kvaser.kvaser_driver import KvaserCanDriver
from .ixxat.ixxat_driver import IxxatCanDriver

register_driver(StubCanDriver.name, StubCanDriver)
register_driver(KvaserCanDriver.name, KvaserCanDriver)
register_driver(IxxatCanDriver.name, IxxatCanDriver)

__all__ = ["StubCanDriver", "KvaserCanDriver", "IxxatCanDriver"]
