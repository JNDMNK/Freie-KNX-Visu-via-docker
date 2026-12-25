"""Values from devices with Modbus TCP: inverters, meters and single registers. Reads only."""

import asyncio
import contextlib
import logging
from collections.abc import Iterable, Mapping
from typing import Any

from .base import DatapointSpec, Driver, DriverError, DriverSink, DriverState, Value
from .modbus_client import MAX_REGISTERS, ModbusClient, ModbusError, Refused
from .modbus_codec import decode, scaled, size_of
from .sunspec import Fields, Model, find_models, read_fields

log = logging.getLogger(__name__)

POLL_SECONDS = 5.0
RETRY_SECONDS = (5, 10, 30)
# Registers that nobody asked for but that save a question of their own.
MAX_GAP = 30
# Then there is no use in asking for the rest.
NO_CONNECTION = "modbus_unreachable"
HOUSE = "house_power"  # the only field that needs two units

type Json = dict[str, Any]


class ModbusDriver(Driver):
    """Asks every device again and again. The devices do not depend on each other."""

    def __init__(
        self, config: dict[str, Any], sink: DriverSink, points: Iterable[DatapointSpec] = ()
    ) -> None:
        self._values: dict[str, Value | None] = {}
        self._lost: set[str] = set()
        super().__init__(config, sink, points)
        self.devices: list[Json] = config.get("devices", [])
        self._clients: dict[tuple[str, int], ModbusClient] = {}
        self._models: dict[tuple[str, int], list[Model]] = {}
        # What is wrong with each device that was asked already. None: nothing.
        self.problems: dict[str, str | None] = {}
        self.alive: dict[str, bool] = {}
        self._tasks: list[asyncio.Task[None]] = []

    def set_points(self, points: Iterable[DatapointSpec]) -> None:
        super().set_points(points)
        self._values = {key: self._values[key] for key in self._values.keys() & self.points.keys()}
        self._lost &= self.points.keys()

    def client(self, host: str, port: int) -> ModbusClient:
        """The one connection to this address: some devices accept only one."""
        return self._clients.setdefault((host, port), ModbusClient(host, port))

    def shared_client(self, host: str, port: int) -> ModbusClient | None:
        """For a test, which must not leave a new connection behind."""
        return self._clients.get((host, port))

    async def start(self) -> None:
        self.sink.state_changed(DriverState.CONNECTING)
        self._tasks = [asyncio.create_task(self._watch(device)) for device in self.devices]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []
        for client in self._clients.values():
            client.close()

    async def list_datapoints(self) -> list[DatapointSpec]:
        return []  # the admin chooses them

    async def read(self, address: str) -> None:
        """What the device said last. The next round brings the rest."""
        self._report(address)

    async def write(self, address: str, value: Value) -> None:
        raise DriverError("write_failed")

    async def _watch(self, device: Json) -> None:
        key, attempt = device["id"], 0
        while True:
            try:
                values, problem = await self._ask(device)
            except ModbusError as error:
                values, problem = None, str(error)
            except Exception:
                log.exception("Reading a Modbus device failed unexpectedly")
                values, problem = None, "modbus_failed"
            if problem and problem != self.problems.get(key):
                log.warning("Modbus device %s: %s", key, problem)
            self.problems[key], self.alive[key] = problem, values is not None
            self._tell_state()
            for point in list(self.points.values()):
                if point.options["device"] != key:
                    continue
                if values is None or point.address not in values:
                    self._lost.add(point.address)
                else:
                    self._lost.discard(point.address)
                    self._values[point.address] = values[point.address]
                self._report(point.address)
            attempt = 0 if values is not None else attempt + 1
            pause = RETRY_SECONDS[min(attempt, len(RETRY_SECONDS)) - 1] if attempt else POLL_SECONDS
            await asyncio.sleep(pause)

    def _tell_state(self) -> None:
        if any(self.alive.values()):
            self.sink.state_changed(DriverState.CONNECTED)
        elif len(self.alive) == len(self.devices):
            self.sink.state_changed(
                DriverState.DISCONNECTED, next(filter(None, self.problems.values()), None)
            )

    def _report(self, address: str) -> None:
        if address in self._lost:
            self.sink.value_lost(address)
        elif address in self._values:
            value = self._values[address]
            if value is None:
                self.sink.value_absent(address)
            else:
                self.sink.value_reported(address, value)

    async def _ask(self, device: Json) -> tuple[dict[str, Value | None], str | None]:
        """One round: values by address, without those that got no answer.

        Raises ModbusError when nothing answered at all.
        """
        client = self.client(device["host"], device["port"])
        await client.connect()
        points = [
            point for point in self.points.values() if point.options["device"] == device["id"]
        ]
        values: dict[str, Value | None] = {}
        problems: list[ModbusError] = []
        answered = False

        units: dict[int, Fields] = {}
        wanted = {
            unit
            for point in points
            if "field" in point.options
            for unit in (point.options["unit"], point.options.get("meter"))
            if unit is not None
        }
        if device["kind"] == "sunspec":
            wanted.add(device["unit"])
        for unit in sorted(wanted):
            try:
                units[unit] = await self._fields(client, device["id"], unit)
                answered = True
            except ModbusError as error:
                problems.append(error)
                if str(error) == NO_CONNECTION:
                    raise
        for point in points:
            if "field" in point.options:
                with contextlib.suppress(KeyError):
                    values[point.address] = field_value(point.options, units)

        waiting = blocks_of(point for point in points if "register" in point.options)
        while waiting:
            block = waiting.pop(0)
            try:
                values |= await _read_block(client, block)
                answered = True
            except ModbusError as error:
                if isinstance(error, Refused):
                    answered = True
                    if len(block) > 1 and str(error) != "modbus_unit":
                        # One of them, or a gap between them, does not exist.
                        waiting[:0] = [[point] for point in block]
                        continue
                problems.append(error)
                if str(error) == NO_CONNECTION:
                    raise
        if problems and not answered:
            raise problems[0]
        return values, str(problems[0]) if problems else None

    async def _fields(self, client: ModbusClient, device: str, unit: int) -> Fields:
        if (device, unit) not in self._models:
            self._models[device, unit] = await find_models(client, unit)
        try:
            return await read_fields(client, unit, self._models[device, unit])
        except ModbusError:
            self._models.pop((device, unit), None)
            raise


def field_value(options: Mapping[str, Any], units: Mapping[int, Fields]) -> float | None:
    """Raises KeyError when a unit it needs did not answer."""
    own = units[options["unit"]]
    if options["field"] != HOUSE:
        return own.get(options["field"])
    # What the inverter gives and what comes from the grid goes into the house.
    parts = own.get("inverter_power"), units[options["meter"]].get("meter_power")
    if parts[0] is None or parts[1] is None:
        return None
    return scaled(parts[0] + parts[1], 1)


def _place(point: DatapointSpec) -> tuple[int, int, int]:
    return point.options["unit"], point.options["function"], point.options["register"]


def _end(point: DatapointSpec) -> int:
    end: int = point.options["register"] + size_of(point.options["type"])
    return end


def blocks_of(points: Iterable[DatapointSpec]) -> list[list[DatapointSpec]]:
    """Registers that lie close together, for one question each."""
    blocks: list[list[DatapointSpec]] = []
    for point in sorted(points, key=_place):
        unit, function, register = _place(point)
        if blocks:
            first = blocks[-1][0]
            end = max(map(_end, blocks[-1]))
            if (
                _place(first)[:2] == (unit, function)
                and register - end <= MAX_GAP
                and _end(point) - first.options["register"] <= MAX_REGISTERS
            ):
                blocks[-1].append(point)
                continue
        blocks.append([point])
    return blocks


async def _read_block(client: ModbusClient, block: list[DatapointSpec]) -> dict[str, float | None]:
    unit, function, start = _place(block[0])
    raw = await client.read(unit, start, max(map(_end, block)) - start, function)
    values = {}
    for point in block:
        options = point.options
        at = (options["register"] - start) * 2
        part = raw[at : at + size_of(options["type"]) * 2]
        number = decode(part, options["type"], options["swapped"])
        values[point.address] = scaled(number, options["factor"])
    return values
