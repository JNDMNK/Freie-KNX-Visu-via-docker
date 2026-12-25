"""Devices that another system offers, before the admin takes them over."""

from dataclasses import dataclass

from .drivers.base import DatapointSpec, ValueType

SENSORS = {
    "temperature": "temperature",
    "humidity": "humidity",
    "illuminance": "illuminance",
    "wind_speed": "wind",
    "energy": "meter",
    "gas": "meter",
    "water": "meter",
}
CONTACTS = {
    **dict.fromkeys(("door", "garage_door", "opening", "window"), "window"),
    **dict.fromkeys(("motion", "occupancy", "presence"), "presence"),
    **dict.fromkeys(("carbon_monoxide", "gas", "moisture", "problem", "safety", "smoke"), "alarm"),
    "tamper": "alarm",
}


@dataclass(frozen=True)
class Found:
    key: str
    kind: str
    name: str
    area: str | None
    slots: dict[str, DatapointSpec]


def sensor_kind(device_class: object, state_class: object, unit: str | None) -> tuple[str, bool]:
    """The kind of device for a class of Home Assistant, and whether it reports numbers."""
    kind = SENSORS.get(str(device_class), "value")
    if kind == "meter" and state_class not in ("total", "total_increasing"):
        kind = "value"
    return kind, unit is not None or bool(state_class) or kind != "value"


def contact_kind(device_class: object) -> tuple[str, ValueType]:
    kind = CONTACTS.get(str(device_class), "value")
    return kind, ValueType.OPEN_CLOSED if kind == "window" else ValueType.SWITCH
