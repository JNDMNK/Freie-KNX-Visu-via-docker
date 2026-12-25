"""A small Home Assistant for the tests, with the messages of the real WebSocket API.

Run it alone with `python -m tests.fake_home_assistant 18123`.
"""

import asyncio
import json
import sys
from typing import Any

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed

TOKEN = "geheimer-schluessel"

type Json = dict[str, Any]


def _state(entity: str, state: str, **attributes: Any) -> Json:
    return {"entity_id": entity, "state": state, "attributes": attributes}


def _states() -> list[Json]:
    return [
        _state(
            "light.stehlampe",
            "off",
            friendly_name="Stehlampe",
            supported_color_modes=["color_temp", "hs"],
            brightness=None,
            rgb_color=None,
            color_temp_kelvin=None,
        ),
        _state(
            "cover.markise",
            "open",
            friendly_name="Markise",
            current_position=70,
            supported_features=15,
        ),
        _state(
            "sensor.balkon",
            "7.5",
            friendly_name="Balkon",
            device_class="temperature",
            unit_of_measurement="°C",
        ),
        _state("sensor.balkon_signal", "90", friendly_name="Balkon Signal"),
        _state("switch.funk", "off", friendly_name="Funksteckdose", assumed_state=True),
        _state("script.nacht", "off", friendly_name="Gute Nacht"),
        _state("sun.sun", "below_horizon", friendly_name="Sonne"),
    ]


REGISTRIES: Json = {
    "config/entity_registry/list": [
        {"entity_id": "light.stehlampe", "device_id": "d1", "area_id": None},
        {"entity_id": "sensor.balkon", "device_id": None, "area_id": "aussen"},
        {"entity_id": "sensor.balkon_signal", "entity_category": "diagnostic"},
    ],
    "config/device_registry/list": [{"id": "d1", "area_id": "kueche"}],
    "config/area_registry/list": [
        {"area_id": "kueche", "name": "Küche"},
        {"area_id": "aussen", "name": "Außen"},
    ],
}


class HomeAssistant:
    def __init__(self) -> None:
        self.states = {state["entity_id"]: state for state in _states()}
        self.calls: list[tuple[str, Json, str]] = []
        self.logins = 0
        self.answers = True  # to commands
        self.hangs = False  # answers nothing at all
        self.port = 0
        self._server: Server | None = None
        self._listeners: dict[ServerConnection, int] = {}

    async def start(self, port: int = 0) -> None:
        self._server = await serve(self._serve, "127.0.0.1", port)
        self.port = next(iter(self._server.sockets)).getsockname()[1]

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def change(self, entity: str, state: str | None, **attributes: Any) -> None:
        new = None
        if state is None:
            self.states.pop(entity)
        else:
            old = self.states[entity]
            new = _state(entity, state, **(old["attributes"] | attributes))
            self.states[entity] = new
        event = {"event_type": "state_changed", "data": {"entity_id": entity, "new_state": new}}
        for socket, number in list(self._listeners.items()):
            await _send(socket, id=number, type="event", event=event)

    async def _serve(self, socket: ServerConnection) -> None:
        try:
            await _send(socket, type="auth_required", ha_version="2026.12.3")
            self.logins += 1
            if json.loads(await socket.recv()).get("access_token") != TOKEN:
                await _send(socket, type="auth_invalid", message="Invalid access token")
                return
            await _send(socket, type="auth_ok", ha_version="2026.12.3")
            async for text in socket:
                await self._handle(socket, json.loads(text))
        except ConnectionClosed:
            pass
        finally:
            self._listeners.pop(socket, None)

    async def _handle(self, socket: ServerConnection, message: Json) -> None:
        number, kind = message["id"], message["type"]
        result: object = None
        if self.hangs:
            return
        if kind == "ping":
            await _send(socket, id=number, type="pong")
            return
        if kind == "subscribe_events":
            self._listeners[socket] = number
        elif kind == "get_states":
            result = list(self.states.values())
        elif kind in REGISTRIES:
            result = REGISTRIES[kind]
        elif kind == "call_service":
            entity, data = message["target"]["entity_id"], message["service_data"]
            self.calls.append((message["service"], data, entity))
            if data.get("brightness_pct") == 13:
                error = {"code": "service_validation_error", "message": "no"}
                await _send(socket, id=number, type="result", success=False, error=error)
                return
            if not self.answers:
                return
            await self._act(message["service"], data, entity)
        await _send(socket, id=number, type="result", success=True, result=result)

    async def _act(self, service: str, data: Json, entity: str) -> None:
        """What the devices do with a command."""
        if entity == "light.stehlampe":
            if service == "turn_off":
                nothing = {"brightness": None, "rgb_color": None, "color_temp_kelvin": None}
                await self.change(entity, "off", **nothing)
                return
            level = data.get("brightness_pct", 100) * 2.55
            changes: Json = {"brightness": round(level), "color_temp_kelvin": 2700}
            if "rgb_color" in data:
                changes |= {"rgb_color": data["rgb_color"], "color_temp_kelvin": None}
            await self.change(entity, "on", **changes)
        elif service == "set_cover_position":
            await self.change(entity, "open", current_position=data["position"])


async def _send(socket: ServerConnection, **message: Any) -> None:
    await socket.send(json.dumps(message))


async def _main(port: int) -> None:
    await HomeAssistant().start(port)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(_main(int(sys.argv[1])))
