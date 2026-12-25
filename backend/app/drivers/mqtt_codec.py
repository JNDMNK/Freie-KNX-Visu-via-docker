"""The only place that translates between MQTT messages and app values.

A message is a text or a JSON object. The options of a datapoint say how to read or write it:

- `topic`: where the messages are
- `path`: the field in a JSON object, like `color.x`; empty for a plain text
- `on`, `off`: the texts for true and false, for a trigger only `on`
- `low`, `high`: what 0 and 100 percent are, for example 0 and 254
- `mired`: a color temperature in mired instead of kelvin
"""

import json
import math
from collections.abc import Mapping
from typing import Any

from .base import BOOLEAN_TYPES, DatapointSpec, Value, ValueType, check_value

VALUE_TYPES = (
    *(ValueType.SWITCH, ValueType.OPEN_CLOSED, ValueType.UP_DOWN, ValueType.TRIGGER),
    *(ValueType.PERCENT, ValueType.NUMBER, ValueType.TEXT, ValueType.KELVIN),
)
MAX_TOPIC, MAX_PATH = 150, 40
MAX_PAYLOAD = 100_000

type Scalar = bool | int | float | str


def check_topic(topic: str) -> str:
    """Raises ValueError. Placeholders are only for searching."""
    topic = topic.strip()
    if not topic or len(topic) > MAX_TOPIC or any(sign in topic for sign in "+#\0"):
        raise ValueError("mqtt_topic_invalid")
    return topic


def address_of(options: Mapping[str, Any], value_type: ValueType, writable: bool) -> str:
    """Unique and readable. A command never shares a datapoint with its status."""
    text = options["topic"]
    if options.get("path"):
        text += f" > {options['path']}"
    if value_type is ValueType.TRIGGER:
        text += f" = {options.get('on', '')}"
    return f"→ {text}" if writable else text


def _text(value: Scalar) -> str:
    return json.dumps(value) if isinstance(value, bool) else str(value)


def _literal(text: str) -> Scalar:
    """In a JSON object `true` and `1` stand for themselves and not for a text."""
    try:
        value = json.loads(text)
    except ValueError:
        return text
    return value if isinstance(value, bool | int | float) else text


def field_of(payload: bytes, path: str) -> Scalar | None:
    """None: this message says nothing about it. Raises ValueError if it is unusable."""
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("too long")
    text = payload.decode()
    if not path:
        return text or None
    value = json.loads(text)
    for name in path.split("."):
        if isinstance(value, dict) and name in value:
            value = value[name]
        elif isinstance(value, list) and name.isdigit() and int(name) < len(value):
            value = value[int(name)]
        else:
            return None
    if not isinstance(value, bool | int | float | str):
        raise ValueError("no value")
    return value


def matches(value: Scalar, options: Mapping[str, Any]) -> bool | None:
    found = _text(value).casefold()
    if found == str(options.get("on", "ON")).casefold():
        return True
    return False if found == str(options.get("off", "OFF")).casefold() else None


def decode(spec: DatapointSpec, payload: bytes) -> Value | None:
    """None: this message says nothing about it. Raises ValueError if it does not fit."""
    options, kind = spec.options, spec.value_type
    value = field_of(payload, options.get("path", ""))
    if value is None:
        return None
    if kind in BOOLEAN_TYPES:
        return matches(value, options)
    if kind is ValueType.TEXT:
        return _text(value)[:200]
    if isinstance(value, bool):
        raise ValueError("no number")
    number = float(value)
    if kind is ValueType.PERCENT:
        low, high = _range(options)
        number = round(min(100.0, max(0.0, (number - low) / (high - low) * 100)), 1)
    elif kind is ValueType.KELVIN and options.get("mired"):
        if number <= 0:
            raise ValueError("no color temperature")
        number = float(round(1_000_000 / number))
    return check_value(kind, number)


def _range(options: Mapping[str, Any]) -> tuple[float, float]:
    low, high = float(options.get("low", 0)), float(options.get("high", 100))
    if low == high or not math.isfinite(low + high):
        raise ValueError("mqtt_range_invalid")
    return low, high


def encode(spec: DatapointSpec, value: Value) -> bytes:
    options, kind = spec.options, spec.value_type
    path = options.get("path", "")
    sent: Scalar
    if kind in BOOLEAN_TYPES or kind is ValueType.TRIGGER:
        text = str(options.get("on", "ON") if value else options.get("off", "OFF"))
        sent = _literal(text) if path else text
    elif isinstance(value, str):
        sent = value
    else:
        number = float(value)
        if kind is ValueType.PERCENT:
            low, high = _range(options)
            number = float(round(low + number / 100 * (high - low)))
        elif kind is ValueType.KELVIN:
            number = float(round(1_000_000 / number if options.get("mired") else number))
        sent = int(number) if number.is_integer() else number
    if not path:
        return _text(sent).encode()
    content: Any = sent
    for name in reversed(path.split(".")):
        content = {name: content}
    return json.dumps(content).encode()
