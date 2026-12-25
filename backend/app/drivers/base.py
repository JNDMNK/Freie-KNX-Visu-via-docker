"""The contract between a building system (KNX, simulator, ...) and the rest of the app.

Everything outside this package knows neutral datapoints only, never bus addresses.
docs/treiber.md explains how to add a driver.
"""

import math
import re
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

type Value = bool | float | str

MAX_TEXT_LENGTH = 200
MODES = ("auto", "comfort", "standby", "economy", "building_protection")
SCENES = range(1, 65)
KELVIN = (1000, 20_000)
COLOR = re.compile(r"#[0-9a-f]{6}")
COLOR_WHITE = re.compile(r"#[0-9a-f]{8}")


class ValueType(StrEnum):
    SWITCH = "switch"  # true = on
    UP_DOWN = "up_down"  # true = down
    TRIGGER = "trigger"  # always true
    OPEN_CLOSED = "open_closed"  # true = open
    PERCENT = "percent"  # 0 to 100, for blinds 100 = closed
    NUMBER = "number"
    TEXT = "text"
    COLOR = "color"  # "#rrggbb"
    COLOR_WHITE = "color_white"  # "#rrggbbww"
    KELVIN = "kelvin"  # color temperature
    SCENE = "scene"  # 1 to 64
    MODE = "mode"  # of the heating, one of MODES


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
    # Only the driver itself understands these, for example {"dpt": "9.001"}.
    options: Mapping[str, Any] = field(default_factory=dict)


class DriverError(Exception):
    """The external system was not reached. The text is an error code for the interface."""


class DriverSink(Protocol):
    """Where a driver reports to. Call it from the event loop only."""

    def state_changed(self, state: DriverState, error: str | None = None) -> None:
        """The error is a code that explains why there is no connection."""

    def value_reported(self, address: str, value: Value) -> None:
        """Report what the external system said, never a value that was only sent."""

    def value_lost(self, address: str) -> None:
        """This value is no longer certain, although the connection is fine."""

    def value_absent(self, address: str) -> None:
        """There is no value right now, for example the color of a lamp that is off."""


class Driver(ABC):
    # Pause between two reads after connecting, so a slow bus is not flooded.
    read_interval: float = 0.0

    def __init__(
        self, config: dict[str, Any], sink: DriverSink, points: Iterable[DatapointSpec] = ()
    ) -> None:
        """The config includes decrypted secrets. Never log it."""
        self.config = config
        self.sink = sink
        self.points: dict[str, DatapointSpec] = {}
        self.set_points(points)

    def set_points(self, points: Iterable[DatapointSpec]) -> None:
        """Called again when the admin changes datapoints while the driver runs."""
        self.points = {point.address: point for point in points}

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
        """Send now or raise DriverError. Never keep a command for later.

        Codes the user sees: `device_offline`, `write_unclear` if it was sent but nobody
        confirmed it, and `write_failed` for everything else.
        """


def check_value(value_type: ValueType, value: object) -> Value:
    """Validate a value from outside. Raises ValueError."""
    if value_type in BOOLEAN_TYPES and isinstance(value, bool):
        return value
    if value_type is ValueType.TRIGGER and value is True:
        return True
    if value_type is ValueType.TEXT and isinstance(value, str) and len(value) <= MAX_TEXT_LENGTH:
        return value
    if isinstance(value, str) and (
        (value_type is ValueType.COLOR and COLOR.fullmatch(value))
        or (value_type is ValueType.COLOR_WHITE and COLOR_WHITE.fullmatch(value))
        or (value_type is ValueType.MODE and value in MODES)
    ):
        return value
    if value_type is ValueType.SCENE and type(value) is int and value in SCENES:
        return value
    if value_type in {ValueType.PERCENT, ValueType.NUMBER, ValueType.KELVIN}:
        # bool is an int in Python, but "true percent" is a mistake.
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError("invalid_value")
        try:
            number = float(value)
        except OverflowError:
            raise ValueError("invalid_value") from None
        low, high = {
            ValueType.PERCENT: (0, 100),
            ValueType.KELVIN: KELVIN,
        }.get(value_type, (-math.inf, math.inf))
        if math.isfinite(number) and low <= number <= high:
            return number
    raise ValueError("invalid_value")
