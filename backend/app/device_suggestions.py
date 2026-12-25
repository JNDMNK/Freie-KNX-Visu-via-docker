"""Suggests devices from datapoints: "Küche Deckenlicht" with its switch, dimmer and status.

An ETS project that defines functions says what belongs together. Without functions the names
decide. Every suggestion is only a guess that the admin confirms.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .devices import COLORS, KINDS
from .drivers.base import ValueType
from .knx_project import Project
from .models import Datapoint, Space

# German and English words that say what an address does, not what it belongs to.
PURPOSE = re.compile(
    r"(?<!\w)(ein\s*/\s*aus|auf\s*/\s*ab|on\s*/\s*off|up\s*/\s*down|schalten|schaltung|status\w*"
    r"|rückm\w*\.?|rueckm\w*\.?|rm|feedback|dimm(?:en|wert|er)?|wert|helligkeit(?:swert)?|absolut"
    r"|relativ|position|höhe|lamellen?(?:position|winkel)?|fahren|bewegen|langzeit|kurzzeit|lang"
    r"|kurz|stopp?|step|switch|brightness|slat|move|value|sperren?"
    r"|farb(?:e|wert|temperatur)|rgbw?|colou?r|soll\w*|ist\w*|setpoint|betriebsart\w*"
    r"|stellgröße\w*|stellwert|mode)(?!\w)",
    re.I,
)
SEPARATORS = re.compile(r"[\s:;,/|_()\[\]\u2013-]+")
BLIND = re.compile(r"jalousie|rolll?ad|rollo|raffstore|markise|beschattung|blind|shutter", re.I)
LIGHT = re.compile(r"licht|leucht|lampe|spot|\bled|strahler|light|lamp", re.I)
SETPOINT = re.compile(r"soll|setpoint", re.I)
STATUS = re.compile(r"(?<!\w)(status|rückm\w*\.?|rueckm\w*\.?|rm|feedback)(?!\w)", re.I)
SLAT = re.compile(r"lamell|winkel|slat", re.I)
VALVE = re.compile(r"stell|heiz|valve|heat", re.I)
STOP = re.compile(r"stop|kurz|step", re.I)
NAMED = (
    ("window", re.compile(r"fenster|tür|kontakt|window|door", re.I)),
    ("presence", re.compile(r"präsenz|bewegung|presence|motion", re.I)),
    ("alarm", re.compile(r"alarm|rauch|leck|störung|smoke", re.I)),
)
BY_DPT = {"1.005": "alarm", "1.018": "presence", "1.009": "window", "1.019": "window"}
BY_UNIT = {
    "°C": "temperature",
    "lx": "illuminance",
    "m/s": "wind",
    "km/h": "wind",
    "Wh": "meter",
    "kWh": "meter",
    "MWh": "meter",
    "m³": "meter",
}


@dataclass
class Suggestion:
    kind: str
    name: str
    space_id: int | None
    slots: dict[str, int]
    source_id: str | None = None


def suggest_devices(
    points: Sequence[Datapoint],
    used: set[int],
    spaces: Sequence[Space],
    project: Project,
    known_sources: set[str],
) -> list[Suggestion]:
    free = {point.id: point for point in points if point.id not in used}
    rooms = {space.source_id: space for space in spaces if space.source_id}
    by_address = {point.address: point for point in free.values() if point.imported}
    found: list[Suggestion] = []

    for function in project.functions:
        members = [by_address[a.address] for a in function.addresses if a.address in by_address]
        members = [point for point in members if point.id in free]
        if function.id in known_sources or not members:
            continue
        device = _control(members, f"{function.name} {members[0].name}")
        if device is None:
            continue
        room = rooms.get(function.space)
        device.name = function.name or _tidy(members[0].name, room)
        device.space_id = room.id if room else None
        device.source_id = function.id
        found.append(device)
        _take(free, device)

    groups: dict[str, list[Datapoint]] = {}
    for point in free.values():
        groups.setdefault(_base(point), []).append(point)
    for members in groups.values():
        device = _control(members, members[0].name)
        if device:
            _name_it(device, SEPARATORS.sub(" ", PURPOSE.sub(" ", members[0].name)), spaces)
            found.append(device)
            _take(free, device)

    for point in free.values():
        if point.readable and point.value_type != ValueType.TRIGGER:
            device = Suggestion(_display_kind(point), "", None, {"value": point.id})
            _name_it(device, STATUS.sub(" ", point.name), spaces)
            found.append(device)
    return found


def match_slots(point: Datapoint, points: Sequence[Datapoint], kind: str) -> dict[str, int]:
    """The slots for a device of this kind that uses `point`, by the names of the datapoints."""
    base = _base(point)
    # The chosen one first, so it wins over others that fit as well.
    members = [point, *(other for other in points if other is not point and _base(other) == base)]
    device = _control(members, kind)
    special = ("blind", "heating")
    if device is None or (device.kind != kind and (device.kind in special or kind in special)):
        return {}
    allowed = KINDS[kind].slots
    return {slot: point_id for slot, point_id in device.slots.items() if slot in allowed}


def _base(point: Datapoint) -> str:
    """The name without the words for its purpose, the same for all that belong together."""
    return SEPARATORS.sub(" ", PURPOSE.sub(" ", point.name)).strip().casefold()


def _take(free: dict[int, Datapoint], device: Suggestion) -> None:
    for point_id in device.slots.values():
        free.pop(point_id, None)


def _first(
    points: Iterable[Datapoint],
    *types: ValueType,
    command: bool,
    name: re.Pattern[str] | None = None,
    without: re.Pattern[str] | None = None,
) -> int | None:
    for point in points:
        if (
            point.value_type in types
            and (point.writable if command else point.readable)
            and (name is None or name.search(point.name))
            and (without is None or not without.search(point.name))
        ):
            return point.id
    return None


def _control(points: list[Datapoint], name: str) -> Suggestion | None:
    """A light, switch, blind or heating made of these datapoints, or None without commands."""
    switch, percent, up_down = ValueType.SWITCH, ValueType.PERCENT, ValueType.UP_DOWN
    number, mode = ValueType.NUMBER, ValueType.MODE
    slots: dict[str, int | None]
    needed: tuple[str, ...]
    degrees = [point for point in points if point.unit == "°C"]
    setpoint = _first(degrees, number, command=True, name=SETPOINT)
    if setpoint or _first(points, mode, command=True):
        slots = {
            "value": _first(degrees, number, command=False, without=SETPOINT),
            "setpoint": setpoint,
            "setpoint_status": _first(degrees, number, command=False, name=SETPOINT),
            "mode": _first(points, mode, command=True),
            "mode_status": _first(points, mode, command=False),
            "heating_status": _first(points, percent, switch, command=False, name=VALVE),
        }
        return Suggestion(
            "heating", "", None, {key: value for key, value in slots.items() if value}
        )
    move = _first(points, up_down, command=True)
    if move or BLIND.search(name):
        slots = {
            "move": move or _first(points, switch, command=True, without=STOP),
            "stop": _first(points, ValueType.TRIGGER, command=True)
            or _first(points, switch, command=True, name=STOP),
            "position": _first(points, percent, command=True, without=SLAT),
            "position_status": _first(points, percent, command=False, without=SLAT),
            "slat": _first(points, percent, command=True, name=SLAT),
            "slat_status": _first(points, percent, command=False, name=SLAT),
        }
        kind, needed = "blind", ("move", "position")
    else:
        slots = {
            "switch": _first(points, switch, command=True),
            "switch_status": _first(points, switch, command=False),
            "brightness": _first(points, percent, command=True),
            "brightness_status": _first(points, percent, command=False),
            "color": _first(points, *COLORS, command=True),
            "color_status": _first(points, *COLORS, command=False),
            "color_temperature": _first(points, ValueType.KELVIN, command=True),
            "color_temperature_status": _first(points, ValueType.KELVIN, command=False),
        }
        kind, needed = "light", ("switch", "brightness", "color", "color_temperature")
        if not LIGHT.search(name) and not any(slots[slot] for slot in needed[1:]):
            kind = "switch"
            slots = {slot: slots[slot] for slot in ("switch", "switch_status")}
    if not any(slots[slot] for slot in needed if slot in slots):
        return None
    return Suggestion(kind, "", None, {key: value for key, value in slots.items() if value})


def _display_kind(point: Datapoint) -> str:
    if point.value_type == ValueType.NUMBER:
        if point.unit == "°C" and SETPOINT.search(point.name):
            return "setpoint"
        humidity = point.unit == "%" and not point.name.lower().startswith("batter")
        return BY_UNIT.get(point.unit or "", "humidity" if humidity else "value")
    if point.value_type in (ValueType.SWITCH, ValueType.OPEN_CLOSED, ValueType.UP_DOWN):
        if kind := BY_DPT.get(str(point.options.get("dpt"))):
            return kind
        for kind, pattern in NAMED:
            if pattern.search(point.name):
                return kind
        if point.value_type == ValueType.OPEN_CLOSED:
            return "window"
    return "value"


def _name_it(device: Suggestion, name: str, spaces: Sequence[Space]) -> None:
    """Finds the room in the name, and leaves it out of the name, as the room shows it."""
    rooms = [
        space
        for space in spaces
        if space.kind not in ("building", "floor", "buildingpart")
        and re.search(rf"(?<!\w){re.escape(space.name)}(?!\w)", name, re.I)
        and space.name
    ]
    room = max(rooms, key=lambda space: len(space.name), default=None)
    device.space_id = room.id if room else None
    device.name = _tidy(name, room)


def _tidy(name: str, room: Space | None) -> str:
    text = " ".join(name.split())
    if room and room.name:
        text = re.sub(rf"(?<!\w){re.escape(room.name)}(?!\w)", "", text, count=1, flags=re.I)
    return " ".join(text.split()).strip(" :-\u2013,/") or name.strip() or "?"
