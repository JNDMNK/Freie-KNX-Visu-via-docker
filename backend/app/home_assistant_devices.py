"""Turns the entities of Home Assistant into devices the admin can take over."""

import hashlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .drivers.base import DatapointSpec, ValueType
from .drivers.home_assistant_codec import ENTITY, MAX_ENTITY, address_of
from .found_devices import Found, contact_kind, sensor_kind

SWITCH, PERCENT, NUMBER = ValueType.SWITCH, ValueType.PERCENT, ValueType.NUMBER
COLORFUL = {"hs", "xy", "rgb", "rgbw", "rgbww"}
# Bits of `supported_features`.
MOVE, POSITION, STOP, TILT = 1 | 2, 4, 8, 128
ONE_SETPOINT = 1
# A moment in time, which would only show up as a technical text.
NO_VALUES = {"date", "timestamp"}

type Json = Mapping[str, Any]


@dataclass
class _Builder:
    entity: str
    attributes: Json
    slots: dict[str, DatapointSpec] = field(default_factory=dict)

    @property
    def features(self) -> int:
        return int(self.attributes.get("supported_features") or 0)

    def _add(
        self, slot: str, value_type: ValueType, part: str, unit: str | None, writable: bool
    ) -> None:
        self.slots[slot] = DatapointSpec(
            address=address_of(self.entity, part, writable),
            name=self.entity,
            value_type=value_type,
            unit=unit,
            readable=not writable,
            writable=writable,
            options={"entity": self.entity, "part": part},
        )

    def status(self, slot: str, kind: ValueType, part: str, unit: str | None = None) -> None:
        # Otherwise Home Assistant only guesses, and a guess is no status.
        if not self.attributes.get("assumed_state"):
            self._add(slot, kind, part, unit, False)

    def command(self, slot: str, kind: ValueType, part: str, unit: str | None = None) -> None:
        self._add(slot, kind, part, unit, True)

    def both(self, slot: str, kind: ValueType, unit: str | None = None, part: str = "") -> None:
        self.command(slot, kind, part or slot, unit)
        self.status(f"{slot}_status", kind, part or slot, unit)


def find_devices(
    states: Iterable[Json], entities: Iterable[Json], devices: Iterable[Json], areas: Iterable[Json]
) -> list[Found]:
    registry = {entity["entity_id"]: entity for entity in entities}
    owners = {device["id"]: device for device in devices}
    names = {area["area_id"]: area["name"] for area in areas}
    found = []
    for state in states:
        entity, attributes = state["entity_id"], state["attributes"]
        entry = registry.get(entity, {})
        build = KINDS.get(entity.partition(".")[0])
        # Settings and technical details, like the strength of the signal, are no devices.
        if build is None or entry.get("entity_category") or entry.get("hidden_by"):
            continue
        if len(entity) > MAX_ENTITY or not ENTITY.fullmatch(entity):
            continue
        builder = _Builder(entity, attributes)
        kind = build(builder)
        if not builder.slots:
            continue
        owner = owners.get(entry.get("device_id"), {})
        found.append(
            Found(
                key="ha:" + hashlib.sha256(entity.encode()).hexdigest()[:32],
                kind=kind,
                name=str(attributes.get("friendly_name") or entity)[:200],
                area=names.get(entry.get("area_id") or owner.get("area_id")),
                slots=builder.slots,
            )
        )
    return sorted(found, key=lambda device: device.name.casefold())


def _switch(b: _Builder) -> str:
    b.command("switch", SWITCH, "switch")
    b.status("switch_status", SWITCH, "state")
    return "switch"


def _light(b: _Builder) -> str:
    _switch(b)
    modes = set(b.attributes.get("supported_color_modes") or [])
    if modes - {"onoff", "unknown"}:
        b.both("brightness", PERCENT, "%")
    if modes & COLORFUL:
        b.both("color", ValueType.COLOR)
    if "color_temp" in modes:
        b.both("color_temperature", ValueType.KELVIN, "K")
    return "light"


def _cover(b: _Builder) -> str:
    if b.features & MOVE == MOVE:
        b.command("move", ValueType.UP_DOWN, "move")
    if b.features & STOP:
        b.command("stop", ValueType.TRIGGER, "stop")
    if b.features & POSITION:
        b.command("position", PERCENT, "position", "%")
    if "current_position" in b.attributes or "current_tilt_position" not in b.attributes:
        b.status("position_status", PERCENT, "position", "%")
    if b.features & TILT:
        b.both("slat", PERCENT, "%", "tilt")
    return "blind"


def _climate(b: _Builder) -> str:
    b.status("value", NUMBER, "measured", "°C")
    if b.features & ONE_SETPOINT:
        b.both("setpoint", NUMBER, "°C")
    if "hvac_action" in b.attributes:
        b.status("heating_status", SWITCH, "heating")
    return "heating"


def _sensor(b: _Builder) -> str:
    device_class = b.attributes.get("device_class")
    unit = b.attributes.get("unit_of_measurement")
    unit = str(unit)[:16] if unit else None
    kind, measured = sensor_kind(device_class, b.attributes.get("state_class"), unit)
    if device_class not in NO_VALUES:
        b.status("value", NUMBER if measured else ValueType.TEXT, "state", unit)
    return kind


def _contact(b: _Builder) -> str:
    kind, value_type = contact_kind(b.attributes.get("device_class"))
    b.status("value", value_type, "state")
    return kind


def _run(b: _Builder) -> str:
    b.command("press", ValueType.TRIGGER, "run")
    return "button"


def _press(b: _Builder) -> str:
    b.command("press", ValueType.TRIGGER, "press")
    return "button"


KINDS: dict[str, Callable[[_Builder], str]] = {
    "light": _light,
    "switch": _switch,
    "input_boolean": _switch,
    "fan": _switch,
    "cover": _cover,
    "climate": _climate,
    "sensor": _sensor,
    "binary_sensor": _contact,
    "scene": _run,
    "script": _run,
    "button": _press,
    "input_button": _press,
}
