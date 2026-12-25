"""What the panel shows: status in words, computed here so that old browsers only fill it in.

The rules are those of `frontend/src/home.ts`: only what the bus reported counts, and everything
that is not certain says so.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..drivers.base import DatapointSpec, Value, ValueType
from ..live import Reading, ReadingState
from ..models import Device, Space

type Look = Callable[[int], tuple[DatapointSpec, Reading] | None]

STATUS_SLOTS = (
    "switch_status",
    "brightness_status",
    "color_status",
    "color_temperature_status",
    "position_status",
    "value",
    "setpoint_status",
    "mode_status",
    "heating_status",
)
ANSWERS = {
    "switch": ("switch_status", "brightness_status"),
    "brightness": ("brightness_status", "switch_status"),
    "color": ("color_status",),
    "color_temperature": ("color_temperature_status",),
    "setpoint": ("setpoint_status",),
    "mode": ("mode_status",),
    "press": ("value",),
    "move": ("position_status",),
    "position": ("position_status",),
    "slat": ("slat_status",),
}
LEVELS = ("brightness", "position", "slat", "color_temperature", "setpoint")
CHOICES = ("color", "mode")
MODES = {
    "auto": "Automatik",
    "comfort": "Komfort",
    "standby": "Standby",
    "economy": "Nacht",
    "building_protection": "Frostschutz",
}
BLACK = {"#000000", "#00000000"}
SENDERS = {"scene": "Szene starten", "button": "Auslösen"}
CONTACTS = {
    "window": ("Geschlossen", "Offen"),
    "presence": ("Niemand da", "Anwesend"),
    "alarm": ("Kein Alarm", "Alarm"),
}
BOOLEANS = {
    ValueType.UP_DOWN: ("Auf", "Ab"),
    ValueType.OPEN_CLOSED: ("Geschlossen", "Offen"),
}
CONTAINERS = ("building", "floor", "buildingpart")


@dataclass
class Status:
    # current, stale, unknown, none without a status address, ready if there is nothing to report
    state: str
    text: str
    active: bool | None = None
    levels: dict[str, float] = field(default_factory=dict)
    chosen: dict[str, str] = field(default_factory=dict)  # the color and the mode
    answers: dict[str, str | None] = field(default_factory=dict)  # when each was last reported


def number(value: float) -> str:
    """At most one decimal, written the German way."""
    return f"{value:,.1f}".removesuffix(".0").translate(str.maketrans(",.", ".,"))


def _describe(device: Device, known: dict[str, tuple[DatapointSpec, Value]]) -> tuple[str, bool]:
    def value(slot: str) -> Value | None:
        return known[slot][1] if slot in known else None

    if device.kind in ("light", "switch"):
        switch, brightness = value("switch_status"), value("brightness_status")
        if switch is not None:
            active = bool(switch)
        elif brightness is not None:
            active = float(brightness) > 0
        elif (color := value("color_status")) is not None:
            active = color not in BLACK
        else:
            return f"{number(float(value('color_temperature_status') or 0))} K", False
        text = "Ein" if active else "Aus"
        if active and brightness is not None:
            text += f", {number(float(brightness))} %"
        return text, active
    if device.kind == "blind":
        position = float(value("position_status") or 0)
        if position <= 0:
            return "Offen", False
        return ("Geschlossen" if position >= 100 else f"{number(position)} % geschlossen"), True
    if device.kind == "heating":
        parts = [
            f"{number(float(found))} °C" if slot == "value" else f"Soll {number(float(found))} °C"
            for slot in ("value", "setpoint_status")
            if (found := value(slot)) is not None
        ]
        if not parts and (mode := value("mode_status")) is not None:
            parts = [MODES[str(mode)]]
        opened = float(value("heating_status") or 0)
        return ", ".join(parts) or ("Heizt" if opened else "Heizt nicht"), opened > 0
    spec, reported = known["value"]
    if isinstance(reported, bool):
        if device.kind in CONTACTS:
            active = reported != device.inverted
            return CONTACTS[device.kind][active], active
        return BOOLEANS.get(spec.value_type, ("Aus", "Ein"))[reported], reported
    if spec.value_type is ValueType.MODE:
        return MODES[str(reported)], False
    text = reported if isinstance(reported, str) else number(reported)
    return f"{text} {spec.unit or ''}".strip(), False


def status_of(device: Device, look: Look) -> Status:
    slots = {binding.slot: binding.datapoint_id for binding in device.bindings}
    found = {slot: seen for slot, point_id in slots.items() if (seen := look(point_id))}

    def reported_at(slot: str) -> str | None:
        reading = found[slot][1] if slot in found else None
        return reading.reported_at.isoformat() if reading and reading.reported_at else None

    result = Status("none", "Keine Statusadresse")
    for command, candidates in ANSWERS.items():
        answer = next((slot for slot in candidates if slot in slots), None)
        if command in slots and answer:
            result.answers[command] = reported_at(answer)
    for slot in LEVELS:
        spec_and_reading = found.get(f"{slot}_status")
        if spec_and_reading and spec_and_reading[1].state is ReadingState.CURRENT:
            result.levels[slot] = float(spec_and_reading[1].value or 0)
    for slot in CHOICES:
        spec_and_reading = found.get(f"{slot}_status")
        if spec_and_reading and spec_and_reading[1].state is ReadingState.CURRENT:
            result.chosen[slot] = str(spec_and_reading[1].value)
    if device.kind in SENDERS and "value" not in slots:
        result.state, result.text = "ready", SENDERS[device.kind]
        return result
    if not any(slot in slots for slot in STATUS_SLOTS):
        return result
    known = {
        slot: (found[slot][0], found[slot][1].value)
        for slot in STATUS_SLOTS
        if slot in found and found[slot][1].value is not None
    }
    if not known:
        result.state, result.text = "unknown", "Status unbekannt"
        return result
    text, active = _describe(device, known)  # type: ignore[arg-type]
    if any(found[slot][1].state is ReadingState.STALE for slot in known):
        result.state, result.text = "stale", f"Veraltet, zuletzt {text}"
    else:
        result.state, result.text, result.active = "current", text, active
    return result


def toggle_of(
    device: Device, slots: dict[str, int], active: bool | None
) -> tuple[str, bool | int] | None:
    """What a tap sends. Nothing while the status is not certain, if it depends on the status."""
    if "scene" in slots and device.number:
        return "scene", device.number
    if "press" in slots:
        return "press", not device.inverted
    if active is None:
        return None
    if "switch" in slots:
        return "switch", not active
    if "brightness" in slots:
        return "brightness", 0 if active else 100
    if "move" in slots:
        return "move", not active
    if "position" in slots:
        return "position", 0 if active else 100
    return None


type Shown = tuple[Device, Status]


def counted(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def summary(shown: Iterable[Shown], look: Look) -> dict[str, tuple[str, list[Device]]]:
    """For each part of the overview its text and devices. Empty parts are left out."""
    parts: dict[str, list[Device]] = {
        name: [] for name in ("alarms", "lights", "windows", "temperatures", "uncertain")
    }
    kinds = {"alarm": "alarms", "light": "lights", "window": "windows"}
    degrees: list[float] = []
    for device, status in shown:
        if status.active and device.kind in kinds:
            parts[kinds[device.kind]].append(device)
        if status.state in ("stale", "unknown"):
            parts["uncertain"].append(device)
        measures = device.kind in ("temperature", "heating") and device.space_id
        if measures and status.state == "current":
            for binding in device.bindings:
                seen = look(binding.datapoint_id) if binding.slot == "value" else None
                if seen and seen[1].value is not None:
                    parts["temperatures"].append(device)
                    degrees.append(float(seen[1].value))
    low, high = (number(min(degrees)), number(max(degrees))) if degrees else ("", "")
    texts = {
        "alarms": counted(len(parts["alarms"]), "Alarm", "Alarme"),
        "lights": counted(len(parts["lights"]), "Licht an", "Lichter an"),
        "windows": f"{len(parts['windows'])} Fenster offen",
        "temperatures": f"{low} °C" if low == high else f"{low} bis {high} °C",
        "uncertain": counted(
            len(parts["uncertain"]), "Gerät ohne sicheren Status", "Geräte ohne sicheren Status"
        ),
    }
    return {name: (texts[name], devices) for name, devices in parts.items() if devices}


@dataclass(frozen=True)
class Room:
    id: int  # 0: devices without a room
    name: str
    place: str  # building and floor above it
    devices: list[Device]


def rooms_of(spaces: Sequence[Space], devices: Sequence[Device]) -> list[Room]:
    """In the order of the house. Buildings and floors count only with devices of their own."""
    known = {space.id for space in spaces}
    rooms: list[Room] = []

    def visit(space: Space, above: tuple[str, ...]) -> None:
        inside = [device for device in devices if device.space_id == space.id]
        if inside or space.kind not in CONTAINERS:
            rooms.append(Room(space.id, space.name, " · ".join(above), inside))
        for child in spaces:
            if child.parent_id == space.id:
                visit(child, (*above, space.name))

    for space in spaces:
        if space.parent_id not in known:
            visit(space, ())
    homeless = [device for device in devices if device.space_id not in known]
    if homeless:
        rooms.append(Room(0, "Ohne Raum", "", homeless))
    return rooms


type Cell = dict[str, Any]


def cells(
    rooms: Sequence[Room], devices: Sequence[Device], usable: dict[int, dict[str, int]], look: Look
) -> dict[str, Cell]:
    """Everything that changes on a page, by the name of the element: d5, r3, c-lights."""
    shown = {device.id: (device, status_of(device, look)) for device in devices}
    result: dict[str, Cell] = {}
    for device, status in shown.values():
        next_command = toggle_of(device, usable[device.id], status.active)
        result[f"d{device.id}"] = {
            "text": status.text,
            "state": status.state,
            "active": status.active,
            "levels": status.levels,
            "chosen": status.chosen,
            "answers": status.answers,
            "toggle": list(next_command) if next_command else None,
        }
    for room in rooms:
        parts = summary([shown[device.id] for device in room.devices], look)
        facts = [parts[name][0] for name in ("lights", "windows", "temperatures") if name in parts]
        count = len(room.devices)
        result[f"r{room.id}"] = {
            "text": " · ".join(facts)
            or (counted(count, "Gerät", "Geräte") if count else "Keine Geräte"),
            "state": "current",
            "active": "lights" in parts,
        }
    parts = summary(shown.values(), look)
    for name in ("alarms", "lights", "windows", "temperatures", "uncertain"):
        text = parts[name][0] if name in parts else ""
        result[f"c-{name}"] = {"text": text, "state": "current", "active": name == "alarms"}
    return result
