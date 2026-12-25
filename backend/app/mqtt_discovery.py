"""Finds devices that announce themselves on MQTT the way Home Assistant expects it.

Zigbee2MQTT, Tasmota, ESPHome and many others do so: one JSON message for each part of a device
at `homeassistant/<kind>/<id>/config`. Its templates are little programs. Only those that just
name a field are understood, anything else is left out instead of guessed.
"""

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .drivers.base import DatapointSpec, ValueType
from .drivers.mqtt_codec import MAX_PATH, address_of, check_topic

SWITCH, PERCENT, NUMBER = ValueType.SWITCH, ValueType.PERCENT, ValueType.NUMBER
TOPIC = re.compile(r"[^/]+/([a-z_]+)/(?:[^/]+/)?[^/]+/config")
# {{ value_json.a.b }} or {{ value_json['a'] }}, also with filters that change nothing here
TEMPLATE = re.compile(
    r"\{\{-?\s*value(?:_json((?:\.\w+|\[\s*(?:'[^'\]]+'|\"[^\"\]]+\"|\d+)\s*\])+))?\s*"
    r"(?:\|\s*(?:float|int|round|is_defined)(?:\([\w\s.,]*\))?\s*)*-?\}\}"
)
PART = re.compile(r"\.(\w+)|\[\s*['\"]?([^'\"\]]+?)['\"]?\s*\]")
# What stands for the value in a template for commands.
PLACE = re.compile(r"\{\{-?\s*\w+\s*(?:\|\s*(?:float|int|round)(?:\([\w\s.,]*\))?\s*)*-?\}\}")
SHORT = {
    "~": "~",
    "avty": "availability",
    "avty_mode": "availability_mode",
    "avty_t": "availability_topic",
    "avty_tpl": "availability_template",
    "bri_cmd_t": "brightness_command_topic",
    "bri_scl": "brightness_scale",
    "bri_stat_t": "brightness_state_topic",
    "bri_val_tpl": "brightness_value_template",
    "cmd_t": "command_topic",
    "cmps": "components",
    "curr_temp_t": "current_temperature_topic",
    "curr_temp_tpl": "current_temperature_template",
    "dev": "device",
    "dev_cla": "device_class",
    "ent_cat": "entity_category",
    "p": "platform",
    "pl_avail": "payload_available",
    "pl_cls": "payload_close",
    "pl_not_avail": "payload_not_available",
    "pl_off": "payload_off",
    "pl_on": "payload_on",
    "pl_open": "payload_open",
    "pl_prs": "payload_press",
    "pl_stop": "payload_stop",
    "pos_clsd": "position_closed",
    "pos_open": "position_open",
    "pos_t": "position_topic",
    "pos_tpl": "position_template",
    "sa": "suggested_area",
    "set_pos_t": "set_position_topic",
    "set_pos_tpl": "set_position_template",
    "stat_cla": "state_class",
    "stat_off": "state_off",
    "stat_on": "state_on",
    "stat_t": "state_topic",
    "stat_val_tpl": "state_value_template",
    "t": "topic",
    "temp_cmd_t": "temperature_command_topic",
    "temp_cmd_tpl": "temperature_command_template",
    "temp_stat_t": "temperature_state_topic",
    "temp_stat_tpl": "temperature_state_template",
    "uniq_id": "unique_id",
    "unit_of_meas": "unit_of_measurement",
    "val_tpl": "value_template",
}
COMMANDS = {"switch", "brightness", "color_temperature", "move", "stop", "position", "setpoint"}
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

type Config = Mapping[str, Any]


class Unusable(Exception):
    """This part needs something the app does not understand."""


@dataclass(frozen=True)
class Found:
    key: str
    kind: str
    name: str
    area: str | None
    slots: dict[str, DatapointSpec]


def find_devices(messages: Mapping[str, bytes]) -> list[Found]:
    found = {}
    for topic, payload in messages.items():
        match = TOPIC.fullmatch(topic)
        if not match:
            continue
        try:
            config = json.loads(payload)
        except ValueError, RecursionError:
            continue
        if not isinstance(config, dict):
            continue
        for kind, part, key in _parts(match[1], _long(config), topic):
            try:
                device = _device(kind, part, key)
            except Unusable, ValueError, TypeError, KeyError, AttributeError:
                continue
            if device:
                found[device.key] = device
    return sorted(found.values(), key=lambda device: device.name.casefold())


def _long(config: Config) -> dict[str, Any]:
    """Full names instead of the short ones, and the common start of all topics."""
    result = {SHORT.get(key, key): value for key, value in config.items()}
    base = result.pop("~", None)
    if isinstance(base, str):
        for key, value in result.items():
            if key.endswith("topic") and isinstance(value, str):
                result[key] = re.sub(r"^~|~$", lambda _: base, value)
        for source in _sources(result):
            for key in ("t", "topic"):
                if isinstance(source.get(key), str):
                    source[key] = re.sub(r"^~|~$", lambda _: base, source[key])
    for key in ("device",):
        if isinstance(result.get(key), dict):
            result[key] = _long(result[key])
    return result


def _sources(config: Config) -> list[dict[str, Any]]:
    several = config.get("availability") or []
    several = several if isinstance(several, list) else [several]
    return [source for source in several if isinstance(source, dict)]


def _parts(kind: str, config: Config, topic: str) -> list[tuple[str, Config, str]]:
    """One message can also hold a whole device with all its parts."""
    if kind != "device":
        return [(kind, config, str(config.get("unique_id") or topic))]
    components = config.get("components")
    if not isinstance(components, dict):
        return []
    common = {key: value for key, value in config.items() if key != "components"}
    return [
        (
            str(part.get("platform")),
            {**common, **part},
            str(part.get("unique_id") or f"{topic}/{name}"),
        )
        for name, raw in components.items()
        if isinstance(raw, dict)
        for part in [_long(raw)]
    ]


def _path(template: object) -> str:
    """The field that a template names."""
    if template is None:
        return ""
    match = TEMPLATE.fullmatch(str(template).strip())
    if not match:
        raise Unusable
    names = [plain or quoted for plain, quoted in PART.findall(match[1] or "")]
    path = ".".join(names)
    if len(path) > MAX_PATH or any("." in name for name in names):
        raise Unusable
    return path


def _command_path(template: object) -> str:
    """The same for a template that makes a command: only an object with just this field."""
    if template is None:
        return ""
    text = str(template).strip()
    if PLACE.fullmatch(text):
        return ""
    names: list[str] = []
    try:
        content = json.loads(PLACE.sub('"@"', text.replace('"{{', "{{").replace('}}"', "}}")))
    except ValueError:
        raise Unusable from None
    while isinstance(content, dict) and len(content) == 1:
        ((name, content),) = content.items()
        names.append(name)
    path = ".".join(names)
    if content != "@" or not names or len(path) > MAX_PATH or any("." in name for name in names):
        raise Unusable
    return path


def _word(value: object) -> str:
    return json.dumps(value) if isinstance(value, bool) else str(value)


@dataclass
class _Builder:
    config: Config
    name: str
    slots: dict[str, DatapointSpec] = field(default_factory=dict)

    def add(
        self,
        slot: str,
        value_type: ValueType,
        topic: object,
        path: str = "",
        unit: str | None = None,
        **options: Any,
    ) -> None:
        """Leaves the slot out if the device has no topic for it."""
        if not topic:
            return
        options = {"topic": check_topic(str(topic)), "path": path, **options}
        sources = _availability(self.config)
        if sources:
            options["availability"] = sources
            options["available_if"] = str(self.config.get("availability_mode", "latest"))
        command = slot in COMMANDS
        self.slots[slot] = DatapointSpec(
            address=address_of(options, value_type, command),
            name=self.name,
            value_type=value_type,
            unit=unit,
            readable=not command,
            writable=command,
            options=options,
        )


def _availability(config: Config) -> list[dict[str, Any]]:
    sources = []
    if config.get("availability_topic"):
        sources.append(_availability_source(config, "availability_topic", "availability_template"))
    for raw in _sources(config):
        sources.append(_availability_source(_long(raw), "topic", "value_template"))
    return sources


def _availability_source(config: Config, topic: str, template: str) -> dict[str, Any]:
    return {
        "topic": check_topic(str(config[topic])),
        "path": _path(config.get(template)),
        "on": _word(config.get("payload_available", "online")),
        "off": _word(config.get("payload_not_available", "offline")),
    }


def _device(kind: str, config: Config, key: str) -> Found | None:
    build = PARTS.get(kind)
    # Settings and technical details, like the strength of the signal, are no devices.
    if build is None or config.get("entity_category"):
        return None
    about = config.get("device") or {}
    owner, own = about.get("name"), config.get("name")
    name = " ".join(str(text) for text in (owner, own) if text) or str(config["unique_id"])
    if owner and own and str(own).startswith(str(owner)):
        name = str(own)
    builder = _Builder(config, name[:200])
    device_kind = build(builder)
    if not builder.slots:
        return None
    area = about.get("suggested_area")
    return Found(
        key="mqtt:" + hashlib.sha256(key.encode()).hexdigest()[:32],
        kind=device_kind,
        name=builder.name,
        area=str(area) if area else None,
        slots=builder.slots,
    )


def _on_off(config: Config, state: bool = False) -> dict[str, str]:
    """The texts of the status can differ from those of the command."""
    on, off = config.get("payload_on", "ON"), config.get("payload_off", "OFF")
    if state:
        on, off = config.get("state_on", on), config.get("state_off", off)
    return {"on": _word(on), "off": _word(off)}


def _switch(b: _Builder) -> str:
    c = b.config
    b.add("switch", SWITCH, c["command_topic"], **_on_off(c))
    path = _path(c.get("value_template"))
    b.add("switch_status", SWITCH, c.get("state_topic"), path, **_on_off(c, state=True))
    return "switch"


def _light(b: _Builder) -> str:
    c = b.config
    high = float(c.get("brightness_scale", 255))
    if c.get("schema") == "json":
        command, state = c["command_topic"], c.get("state_topic")
        modes = c.get("supported_color_modes") or []
        b.add("switch", SWITCH, command, "state", on="ON", off="OFF")
        b.add("switch_status", SWITCH, state, "state", on="ON", off="OFF")
        if c.get("brightness") or set(modes) - {"onoff"}:
            b.add("brightness", PERCENT, command, "brightness", "%", low=0, high=high)
            b.add("brightness_status", PERCENT, state, "brightness", "%", low=0, high=high)
        if "color_temp" in modes:
            mired = not c.get("color_temp_kelvin")
            for slot, topic in (
                ("color_temperature", command),
                ("color_temperature_status", state),
            ):
                b.add(slot, ValueType.KELVIN, topic, "color_temp", "K", mired=mired)
        return "light"
    if c.get("schema", "basic") != "basic":
        raise Unusable
    b.add("switch", SWITCH, c["command_topic"], **_on_off(c))
    path = _path(c.get("state_value_template", c.get("value_template")))
    b.add("switch_status", SWITCH, c.get("state_topic"), path, **_on_off(c))
    if c.get("brightness_command_topic") and not c.get("brightness_command_template"):
        path = _path(c.get("brightness_value_template"))
        b.add("brightness", PERCENT, c["brightness_command_topic"], "", "%", low=0, high=high)
        b.add(
            "brightness_status",
            PERCENT,
            c.get("brightness_state_topic"),
            path,
            "%",
            low=0,
            high=high,
        )
    return "light"


def _cover(b: _Builder) -> str:
    c = b.config
    if c.get("command_topic"):
        close, open_ = c.get("payload_close", "CLOSE"), c.get("payload_open", "OPEN")
        if close is not None and open_ is not None:
            words = {"on": _word(close), "off": _word(open_)}
            b.add("move", ValueType.UP_DOWN, c["command_topic"], **words)
        if (stop := c.get("payload_stop", "STOP")) is not None:
            b.add("stop", ValueType.TRIGGER, c["command_topic"], on=_word(stop))
    # Here 100 percent is closed, there it is mostly open.
    ends = {
        "low": float(c.get("position_open", 100)),
        "high": float(c.get("position_closed", 0)),
    }
    if ends["low"] == ends["high"]:
        raise Unusable
    path = _path(c.get("position_template", c.get("value_template")))
    b.add("position_status", PERCENT, c.get("position_topic"), path, "%", **ends)
    if c.get("set_position_topic"):
        path = _command_path(c.get("set_position_template"))
        b.add("position", PERCENT, c["set_position_topic"], path, "%", **ends)
    return "blind"


def _sensor(b: _Builder) -> str:
    c = b.config
    unit = c.get("unit_of_measurement")
    unit = str(unit)[:16] if unit else None
    kind = SENSORS.get(str(c.get("device_class")), "value")
    if kind == "meter" and c.get("state_class") not in ("total", "total_increasing"):
        kind = "value"
    measured = unit is not None or c.get("state_class") or kind != "value"
    path = _path(c.get("value_template"))
    b.add("value", NUMBER if measured else ValueType.TEXT, c["state_topic"], path, unit)
    return kind


def _contact(b: _Builder) -> str:
    c = b.config
    kind = CONTACTS.get(str(c.get("device_class")), "value")
    value_type = ValueType.OPEN_CLOSED if kind == "window" else SWITCH
    b.add("value", value_type, c["state_topic"], _path(c.get("value_template")), **_on_off(c))
    return kind


def _climate(b: _Builder) -> str:
    c = b.config
    path = _path(c.get("current_temperature_template"))
    b.add("value", NUMBER, c.get("current_temperature_topic"), path, "°C")
    path = _path(c.get("temperature_state_template"))
    b.add("setpoint_status", NUMBER, c.get("temperature_state_topic"), path, "°C")
    path = _command_path(c.get("temperature_command_template"))
    b.add("setpoint", NUMBER, c.get("temperature_command_topic"), path, "°C")
    return "heating"


PARTS: dict[str, Callable[[_Builder], str]] = {
    "switch": _switch,
    "light": _light,
    "cover": _cover,
    "sensor": _sensor,
    "binary_sensor": _contact,
    "climate": _climate,
}
