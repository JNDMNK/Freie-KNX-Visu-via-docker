"""What kinds of devices exist, which datapoints each needs, and how to check a binding.

The kinds are neutral: nothing here knows group addresses or a certain driver.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from .drivers.base import Value, ValueType
from .models import Datapoint, Device

SWITCH, UP_DOWN, TRIGGER = ValueType.SWITCH, ValueType.UP_DOWN, ValueType.TRIGGER
OPEN_CLOSED, PERCENT, NUMBER = ValueType.OPEN_CLOSED, ValueType.PERCENT, ValueType.NUMBER
KELVIN, SCENE, MODE = ValueType.KELVIN, ValueType.SCENE, ValueType.MODE
COLORS = (ValueType.COLOR, ValueType.COLOR_WHITE)
ON_OFF = (SWITCH, OPEN_CLOSED, UP_DOWN)


@dataclass(frozen=True)
class Slot:
    """A place for one datapoint. Commands and their status are always separate slots."""

    types: tuple[ValueType, ...]
    command: bool


@dataclass(frozen=True)
class Kind:
    category: str  # groups the tiles of a room
    slots: Mapping[str, Slot]


def _pair(name: str, *types: ValueType) -> dict[str, Slot]:
    return {name: Slot(types, True), f"{name}_status": Slot(types, False)}


def _display(category: str, *types: ValueType) -> Kind:
    return Kind(category, {"value": Slot(types, False)})


KINDS: dict[str, Kind] = {
    "light": Kind(
        "light",
        _pair("switch", SWITCH)
        | _pair("brightness", PERCENT)
        | _pair("color", *COLORS)
        | _pair("color_temperature", KELVIN),
    ),
    "switch": Kind("other", _pair("switch", SWITCH)),
    "blind": Kind(
        "shading",
        {"move": Slot((UP_DOWN, SWITCH), True), "stop": Slot((TRIGGER, SWITCH), True)}
        | _pair("position", PERCENT)
        | _pair("slat", PERCENT),
    ),
    # A room with a thermostat: `value` is the measured temperature.
    "heating": Kind(
        "climate",
        {"value": Slot((NUMBER,), False)}
        | _pair("setpoint", NUMBER)
        | _pair("mode", MODE)
        | {"heating_status": Slot((SWITCH, PERCENT), False)},
    ),
    # Recalls the scene with the number of the device.
    "scene": Kind("scene", {"scene": Slot((SCENE,), True)}),
    # Always sends the same: on, or off for an inverted device.
    "button": Kind(
        "scene", {"press": Slot((TRIGGER, *ON_OFF), True), "value": Slot(ON_OFF, False)}
    ),
    "temperature": _display("climate", NUMBER),
    "setpoint": _display("climate", NUMBER),  # a wanted temperature, not a measured one
    "humidity": _display("climate", NUMBER, PERCENT),
    "wind": _display("climate", NUMBER),
    "illuminance": _display("climate", NUMBER),
    "window": _display("security", *ON_OFF),
    "presence": _display("security", *ON_OFF),
    "alarm": _display("security", *ON_OFF),
    "meter": _display("other", NUMBER),
    "value": _display("other", *(kind for kind in ValueType if kind is not TRIGGER)),
}


def fits(slot: Slot, point: Datapoint) -> bool:
    return point.value_type in slot.types and (point.writable if slot.command else point.readable)


def check_slots(kind: str, slots: Mapping[str, int], points: Mapping[int, Datapoint]) -> bool:
    """Whether every datapoint exists and does what its slot needs, and at least one is set."""
    definition = KINDS[kind]
    return bool(slots) and all(
        name in definition.slots
        and point_id in points
        and fits(definition.slots[name], points[point_id])
        for name, point_id in slots.items()
    )


def fixed_value(device: Device, slot: str, value_type: str) -> Value | None:
    """What a scene or a push button sends. None for everything that takes any value."""
    if slot == "scene":
        return device.number
    if slot == "press":
        return value_type == TRIGGER or not device.inverted
    return None
