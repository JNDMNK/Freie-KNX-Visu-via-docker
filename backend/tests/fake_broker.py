"""A small MQTT broker (version 3.1.1) with a lamp, a blind and a sensor from Zigbee2MQTT.

Only what the driver needs. Started by the tests, or for the browser tests with
`python -m tests.fake_broker 18830`.
"""

import asyncio
import contextlib
import json
import sys
from typing import Any

CONNECT, CONNACK, PUBLISH, PUBACK, SUBSCRIBE, SUBACK = 1, 2, 3, 4, 8, 9
UNSUBSCRIBE, UNSUBACK, PINGREQ, PINGRESP, DISCONNECT = 10, 11, 12, 13, 14
USER, PASSWORD = "visu", "geheim"

BASE = "zigbee2mqtt"
AVAILABILITY = [
    {"topic": f"{BASE}/bridge/state", "value_template": "{{ value_json.state }}"},
]


def _entity(name: str, own: str | None, **more: Any) -> dict[str, Any]:
    return {
        "availability": [
            *AVAILABILITY,
            {"topic": f"{BASE}/{name}/availability", "value_template": "{{ value_json.state }}"},
        ],
        "availability_mode": "all",
        "device": {"identifiers": [name], "name": name},
        "name": own,
        "state_topic": f"{BASE}/{name}",
        "unique_id": f"{name}_{own}",
        **more,
    }


DISCOVERY = {
    "homeassistant/light/0x1/light/config": _entity(
        "Leselampe",
        None,
        schema="json",
        brightness=True,
        brightness_scale=254,
        supported_color_modes=["color_temp"],
        command_topic=f"{BASE}/Leselampe/set",
    ),
    "homeassistant/sensor/0x2/temperature/config": _entity(
        "Balkon",
        "Temperatur",
        device_class="temperature",
        state_class="measurement",
        unit_of_measurement="°C",
        value_template="{{ value_json.temperature }}",
    ),
    "homeassistant/sensor/0x2/linkquality/config": _entity(
        "Balkon",
        "Linkquality",
        entity_category="diagnostic",
        value_template="{{ value_json.linkquality }}",
    ),
    "homeassistant/binary_sensor/0x3/contact/config": _entity(
        "Balkontür",
        "Tür",
        device_class="door",
        payload_on=False,
        payload_off=True,
        value_template="{{ value_json.contact }}",
    ),
    "homeassistant/cover/0x4/cover/config": _entity(
        "Markise",
        None,
        command_topic=f"{BASE}/Markise/set",
        position_topic=f"{BASE}/Markise",
        position_template="{{ value_json.position }}",
        set_position_topic=f"{BASE}/Markise/set",
        set_position_template='{"position": {{ position }} }',
    ),
}
STATES: dict[str, dict[str, Any]] = {
    "Leselampe": {"state": "OFF", "brightness": 127, "color_temp": 250},
    "Balkon": {"temperature": 7.5, "linkquality": 90},
    "Balkontür": {"contact": True},
    "Markise": {"state": "OPEN", "position": 100},
}


def _matches(pattern: str, topic: str) -> bool:
    wanted, given = pattern.split("/"), topic.split("/")
    for index, part in enumerate(wanted):
        if part == "#":
            return True
        if index >= len(given) or part not in ("+", given[index]):
            return False
    return len(wanted) == len(given)


def _packet(kind: int, body: bytes, flags: int = 0) -> bytes:
    size, length = len(body), b""
    while True:
        size, digit = divmod(size, 128)
        length += bytes([digit | (128 if size else 0)])
        if not size:
            return bytes([kind << 4 | flags]) + length + body


def _text(data: bytes, at: int) -> tuple[str, int]:
    size = int.from_bytes(data[at : at + 2])
    return data[at + 2 : at + 2 + size].decode(), at + 2 + size


class Broker:
    def __init__(self) -> None:
        self.retained: dict[str, bytes] = {}
        self.received: list[tuple[str, bytes, int]] = []  # topic, payload, flags
        self.clients: dict[asyncio.StreamWriter, set[str]] = {}
        self.answers = True  # the devices react to commands
        self.port = 0
        self._server: asyncio.Server | None = None
        for topic, config in DISCOVERY.items():
            self.retained[topic] = json.dumps(config).encode()
        for name, state in STATES.items():
            self.retained[f"{BASE}/{name}"] = json.dumps(state).encode()
            self.retained[f"{BASE}/{name}/availability"] = b'{"state": "online"}'
        self.retained[f"{BASE}/bridge/state"] = b'{"state": "online"}'

    async def start(self, port: int = 0) -> None:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self._server:
            self._server.close()
        for writer in list(self.clients):
            writer.close()

    def publish(self, topic: str, payload: bytes | str, retain: bool = True) -> None:
        payload = payload.encode() if isinstance(payload, str) else payload
        if retain:
            self.retained[topic] = payload
        for writer, patterns in self.clients.items():
            if any(_matches(pattern, topic) for pattern in patterns):
                self._send(writer, topic, payload)

    def _send(self, writer: asyncio.StreamWriter, topic: str, payload: bytes) -> None:
        name = topic.encode()
        writer.write(_packet(PUBLISH, len(name).to_bytes(2) + name + payload))

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(asyncio.IncompleteReadError, ConnectionError):
            while True:
                first = (await reader.readexactly(1))[0]
                size = shift = 0
                while True:
                    digit = (await reader.readexactly(1))[0]
                    size |= (digit & 127) << shift
                    shift += 7
                    if digit < 128:
                        break
                if not self._handle(writer, first >> 4, first & 15, await reader.readexactly(size)):
                    break
                await writer.drain()
        self.clients.pop(writer, None)
        writer.close()

    def _handle(self, writer: asyncio.StreamWriter, kind: int, flags: int, body: bytes) -> bool:
        match kind:
            case 1:
                accepted = self._login(body)
                writer.write(_packet(CONNACK, bytes([0, 0 if accepted else 4])))
                if accepted:
                    self.clients[writer] = set()
                return accepted
            case 3:
                topic, at = _text(body, 0)
                if flags & 6:
                    writer.write(_packet(PUBACK, body[at : at + 2]))
                    at += 2
                self.received.append((topic, body[at:], flags))
                self._act(topic, body[at:])
            case 8:
                at, codes = 2, b""
                patterns = []
                while at < len(body):
                    pattern, at = _text(body, at)
                    codes += bytes([body[at]])
                    at += 1
                    patterns.append(pattern)
                writer.write(_packet(SUBACK, body[:2] + codes))
                self.clients[writer].update(patterns)
                for topic, payload in self.retained.items():
                    if any(_matches(pattern, topic) for pattern in patterns):
                        self._send(writer, topic, payload)
            case 10:
                at = 2
                while at < len(body):
                    pattern, at = _text(body, at)
                    self.clients[writer].discard(pattern)
                writer.write(_packet(UNSUBACK, body[:2]))
            case 12:
                writer.write(_packet(PINGRESP, b""))
            case 14:
                return False
        return True

    def _login(self, body: bytes) -> bool:
        _, at = _text(body, 0)
        flags = body[at + 1]
        _, at = _text(body, at + 4)
        if not flags & 128:
            return False
        user, at = _text(body, at)
        return (user, _text(body, at)[0]) == (USER, PASSWORD)

    def _act(self, topic: str, payload: bytes) -> None:
        """What the devices do with a command."""
        name = topic.removeprefix(f"{BASE}/").removesuffix("/set")
        if not self.answers or name not in STATES:
            return
        state = json.loads(self.retained[f"{BASE}/{name}"])
        text = payload.decode()
        if text in ("OPEN", "CLOSE"):
            state |= {"state": text, "position": 100 if text == "OPEN" else 0}
        elif text.startswith("{"):
            state |= json.loads(text)
        self.publish(f"{BASE}/{name}", json.dumps(state))


async def _main(port: int) -> None:
    await Broker().start(port)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(_main(int(sys.argv[1])))
