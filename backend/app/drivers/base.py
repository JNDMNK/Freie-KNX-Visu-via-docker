"""The contract between a building system (KNX, simulator, ...) and the rest of the app.

Everything outside this package knows neutral datapoints only, never bus addresses.
docs/treiber.md explains how to add a driver.
"""

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

type Value = bool | float | str

MAX_TEXT_LENGTH = 200


class ValueType(StrEnum):
    SWITCH = "switch"  # true = on
    UP_DOWN = "up_down"  # true = down
    TRIGGER = "trigger"  # always true
    OPEN_CLOSED = "open_closed"  # true = open
    PERCENT = "percent"  # 0 to 100, for blinds 100 = closed
    NUMBER = "number"
    TEXT = "text"


BOOLEAN_TYPES = {ValueType.SWITCH, ValueType.UP_DOWN, ValueType.OPEN_CLOSED}


class DriverState(StrEnum):
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"


@dataclass(frozen=True)
class DatapointSpec:
    """One address of the external system. Commands and status are separate datapoints."""

    address: str
    name: str
    value_type: ValueType
    unit: str | None = None
    readable: bool = False
    writable: bool = False


class DriverError(Exception):
    """The command did not reach the external system."""


class DriverSink(Protocol):
    """Where a driver reports to. Call it from the event loop only."""

    def state_changed(self, state: DriverState) -> None: ...

    def value_reported(self, address: str, value: Value) -> None:
        """Report what the external system said, never a value that was only sent."""


class Driver(ABC):
    # Pause between two reads after connecting, so a slow bus is not flooded.
    read_interval: float = 0.0

    def __init__(self, config: dict[str, Any], sink: DriverSink) -> None:
        self.config = config
        self.sink = sink

    @abstractmethod
    async def start(self) -> None:
        """Begin connecting and return at once. Reconnecting is the driver's own job."""

    @abstractmethod
    async def stop(self) -> None:
        """Disconnect and end all tasks."""

    @abstractmethod
    async def list_datapoints(self) -> list[DatapointSpec]:
        """Datapoints the system announces by itself; empty if it cannot."""

    @abstractmethod
    async def read(self, address: str) -> None:
        """Ask for the current value. The answer arrives through the sink."""

    @abstractmethod
    async def write(self, address: str, value: Value) -> None:
        """Send now or raise DriverError. Never keep a command for later."""


def check_value(value_type: ValueType, value: object) -> Value:
    """Validate a value from outside. Raises ValueError."""
    if value_type in BOOLEAN_TYPES and isinstance(value, bool):
        return value
    if value_type is ValueType.TRIGGER and value is True:
        return True
    if value_type is ValueType.TEXT and isinstance(value, str) and len(value) <= MAX_TEXT_LENGTH:
        return value
    if value_type in {ValueType.PERCENT, ValueType.NUMBER}:
        # bool is an int in Python, but "true percent" is a mistake.
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError("invalid_value")
        try:
            number = float(value)
        except OverflowError:
            raise ValueError("invalid_value") from None
        if math.isfinite(number) and (value_type is ValueType.NUMBER or 0 <= number <= 100):
            return number
    raise ValueError("invalid_value")
