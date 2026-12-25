"""The only place that translates between Home Assistant and app values.

The options of a datapoint name the entity and the part of it, for example
{"entity": "light.kitchen", "part": "brightness"}.
"""

import re
from collections.abc import Mapping
from typing import Any

from .base import MAX_TEXT_LENGTH, DatapointSpec, Value, ValueType, check_value

ENTITY = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
MAX_ENTITY = 170  # leaves room for the part in the address
UNAVAILABLE = "unavailable"

type Json = dict[str, Any]
type State = Mapping[str, Any]  # as Home Assistant sends it: state, attributes, ...


def address_of(entity: str, part: str, writable: bool) -> str:
    """Unique and readable. A command never shares a datapoint with its status."""
    text = f"{entity} > {part}"
    return f"→ {text}" if writable else text


def read(point: DatapointSpec, state: State) -> Value | None:
    """None: there is no value right now. Raises ValueError for one that does not fit."""
    text = state["state"]
    attributes = state["attributes"]
    raw: object
    match point.options["part"]:
        case "state" if point.value_type is ValueType.NUMBER:
            raw = None if text == "unknown" else float(text)
        case "state" if point.value_type is ValueType.TEXT:
            raw = None if text == "unknown" else str(text)[:MAX_TEXT_LENGTH]
        case "state":
            raw = {"on": True, "off": False}.get(text)
        case "brightness":
            raw = 0 if text == "off" else _brightness(attributes.get("brightness"))
        case "color":
            raw = _color(attributes.get("rgb_color"))
        case "color_temperature":
            raw = attributes.get("color_temp_kelvin")
        case "position":
            raw = _closed(attributes.get("current_position"))
            if raw is None and "current_position" not in attributes:
                raw = {"open": 0, "closed": 100}.get(text)
        case "tilt":
            raw = _closed(attributes.get("current_tilt_position"))
        case "measured":
            raw = attributes.get("current_temperature")
        case "setpoint":
            raw = attributes.get("temperature")
        case "heating":
            action = attributes.get("hvac_action")
            raw = None if action is None else action in ("heating", "preheating")
        case _:
            raise ValueError("invalid_value")
    return None if raw is None else check_value(point.value_type, raw)


def _brightness(level: float | None) -> float | None:
    """A lamp that is barely on must not look like it is off."""
    return None if level is None else min(100, max(1, round(level / 2.55)))


def _closed(position: float | None) -> float | None:
    """There 100 percent is open, here it is closed."""
    return None if position is None else min(100, max(0, 100 - position))


def _color(rgb: list[int] | None) -> str | None:
    if rgb is None:
        return None
    red, green, blue = rgb
    return f"#{red:02x}{green:02x}{blue:02x}"


def command(point: DatapointSpec, value: Value) -> tuple[str, Json]:
    """The service that does it, and its data."""
    amount = 0.0 if isinstance(value, str) else float(value)
    match point.options["part"]:
        case "switch":
            return "turn_on" if value else "turn_off", {}
        case "brightness":
            if amount == 0:
                return "turn_off", {}
            return "turn_on", {"brightness_pct": max(1, round(amount))}
        case "color":
            text = str(value)
            return "turn_on", {"rgb_color": [int(text[at : at + 2], 16) for at in (1, 3, 5)]}
        case "color_temperature":
            return "turn_on", {"color_temp_kelvin": round(amount)}
        case "move":
            return "close_cover" if value else "open_cover", {}
        case "stop":
            return "stop_cover", {}
        case "position":
            return "set_cover_position", {"position": round(100 - amount)}
        case "tilt":
            return "set_cover_tilt_position", {"tilt_position": round(100 - amount)}
        case "setpoint":
            return "set_temperature", {"temperature": amount}
        case "run":
            return "turn_on", {}
        case "press":
            return "press", {}
    raise ValueError("invalid_value")
