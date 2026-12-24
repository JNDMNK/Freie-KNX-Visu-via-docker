"""A small example house without hardware, for trying out, demos and tests.

It behaves like a bus: commands go to one address, and only a moment later does the
matching status address report what really happened.
"""

import asyncio
from collections.abc import Coroutine, Iterable
from typing import Any

from .base import DatapointSpec, Driver, DriverError, DriverSink, DriverState, Value, ValueType

SWITCH, PERCENT, NUMBER = ValueType.SWITCH, ValueType.PERCENT, ValueType.NUMBER


def _command(address: str, name: str, kind: ValueType, unit: str | None = None) -> DatapointSpec:
    return DatapointSpec(address, name, kind, unit, writable=True)


def _status(address: str, name: str, kind: ValueType, unit: str | None = None) -> DatapointSpec:
    return DatapointSpec(address, name, kind, unit, readable=True)


# Names are example data, like the names in an imported project, not interface texts.
DATAPOINTS = [
    _command("kitchen/light/switch", "Küche Deckenlicht: Schalten", SWITCH),
    _status("kitchen/light/switch-status", "Küche Deckenlicht: Status", SWITCH),
    _status("kitchen/window", "Küche Fenster: Status", ValueType.OPEN_CLOSED),
    _command("living/lamp/switch", "Wohnzimmer Stehlampe: Schalten", SWITCH),
    _status("living/lamp/switch-status", "Wohnzimmer Stehlampe: Status", SWITCH),
    _command("living/lamp/brightness", "Wohnzimmer Stehlampe: Helligkeit", PERCENT, "%"),
    _status(
        "living/lamp/brightness-status", "Wohnzimmer Stehlampe: Helligkeit Status", PERCENT, "%"
    ),
    _command("living/blind/move", "Wohnzimmer Jalousie: Fahren", ValueType.UP_DOWN),
    _command("living/blind/stop", "Wohnzimmer Jalousie: Stopp", ValueType.TRIGGER),
    _command("living/blind/position", "Wohnzimmer Jalousie: Position", PERCENT, "%"),
    _status("living/blind/position-status", "Wohnzimmer Jalousie: Position Status", PERCENT, "%"),
    _command("living/blind/slat", "Wohnzimmer Jalousie: Lamelle", PERCENT, "%"),
    _status("living/blind/slat-status", "Wohnzimmer Jalousie: Lamelle Status", PERCENT, "%"),
    _command("living/climate/setpoint", "Wohnzimmer Heizung: Solltemperatur", NUMBER, "°C"),
    _status(
        "living/climate/setpoint-status", "Wohnzimmer Heizung: Solltemperatur Status", NUMBER, "°C"
    ),
    _status("living/climate/temperature", "Wohnzimmer Heizung: Isttemperatur", NUMBER, "°C"),
    _status("outside/temperature", "Außen: Temperatur", NUMBER, "°C"),
]

INITIAL_STATE: dict[str, Value] = {
    "kitchen/light/switch-status": False,
    "kitchen/window": False,
    "living/lamp/switch-status": True,
    "living/lamp/brightness-status": 60.0,
    "living/blind/position-status": 30.0,
    "living/blind/slat-status": 50.0,
    "living/climate/setpoint-status": 21.5,
    "living/climate/temperature": 21.2,
    "outside/temperature": 4.0,
}

BLIND_STEP = 10.0
MIN_SETPOINT, MAX_SETPOINT = 5.0, 35.0


class SimulatorDriver(Driver):
    def __init__(
        self,
        config: dict[str, Any],
        sink: DriverSink,
        points: Iterable[DatapointSpec] = (),
        delay: float = 0.3,
        weather_interval: float = 5.0,
    ) -> None:
        super().__init__(config, sink, points)
        self._delay = delay
        self._weather_interval = weather_interval
        self._connected = False
        self._values = dict(INITIAL_STATE)
        self._tasks: set[asyncio.Task[None]] = set()
        self._blind: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self.sink.state_changed(DriverState.CONNECTING)
        self.restore()

    async def stop(self) -> None:
        tasks = list(self._tasks)
        self.interrupt()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def list_datapoints(self) -> list[DatapointSpec]:
        return list(DATAPOINTS)

    async def read(self, address: str) -> None:
        self._require_connection()
        if address in self._values:
            self.sink.value_reported(address, self._values[address])

    async def write(self, address: str, value: Value) -> None:
        self._require_connection()
        self._spawn(self._execute(address, value))

    # What only a simulator can do: play the parts of the house outside the app.

    def interrupt(self) -> None:
        """Pull the plug. Commands on their way are lost, as on a real bus."""
        self._connected = False
        for task in self._tasks:
            task.cancel()
        self.sink.state_changed(DriverState.DISCONNECTED)

    def restore(self) -> None:
        if self._connected:
            return
        self._connected = True
        self.sink.state_changed(DriverState.CONNECTED)
        self._spawn(self._weather())

    def press_wall_switch(self) -> None:
        """Somebody switches the kitchen light on the wall. The app sent nothing."""
        self._require_connection()
        address = "kitchen/light/switch-status"
        self._report(address, not self._values[address])

    def _require_connection(self) -> None:
        if not self._connected:
            raise DriverError("not_connected")

    def _spawn(self, work: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _report(self, address: str, value: Value) -> None:
        self._values[address] = value
        self.sink.value_reported(address, value)

    async def _execute(self, address: str, value: Value) -> None:
        await asyncio.sleep(self._delay)
        match address:
            case "kitchen/light/switch":
                self._report("kitchen/light/switch-status", value)
            case "living/lamp/switch":
                self._report("living/lamp/switch-status", value)
                self._report("living/lamp/brightness-status", 100.0 if value else 0.0)
            case "living/lamp/brightness":
                self._report("living/lamp/switch-status", float(value) > 0)
                self._report("living/lamp/brightness-status", value)
            case "living/blind/move":
                self._move_blind(100.0 if value else 0.0)
            case "living/blind/position":
                self._move_blind(float(value))
            case "living/blind/stop":
                self._stop_blind()
            case "living/blind/slat":
                self._report("living/blind/slat-status", value)
            case "living/climate/setpoint":
                setpoint = min(MAX_SETPOINT, max(MIN_SETPOINT, float(value)))
                self._report("living/climate/setpoint-status", setpoint)

    def _stop_blind(self) -> None:
        if self._blind:
            self._blind.cancel()
            self._blind = None

    def _move_blind(self, target: float) -> None:
        self._stop_blind()
        self._blind = self._spawn(self._drive_blind(target))

    async def _drive_blind(self, target: float) -> None:
        address = "living/blind/position-status"
        while (position := float(self._values[address])) != target:
            await asyncio.sleep(self._delay)
            step = max(-BLIND_STEP, min(BLIND_STEP, target - position))
            self._report(address, position + step)

    async def _weather(self) -> None:
        """Room follows the setpoint; outside swings, so something always moves."""
        tick = 0
        while True:
            await asyncio.sleep(self._weather_interval)
            tick += 1
            room = float(self._values["living/climate/temperature"])
            setpoint = float(self._values["living/climate/setpoint-status"])
            if abs(setpoint - room) >= 0.1:
                room += 0.1 if setpoint > room else -0.1
                self._report("living/climate/temperature", round(room, 1))
            outside = 4.0 + 0.1 * abs(tick % 20 - 10)
            self._report("outside/temperature", round(outside, 1))
