import asyncio
from collections.abc import Awaitable, Callable

import pytest

from app.access import Access
from app.drivers.base import (
    DatapointSpec,
    Driver,
    DriverError,
    DriverSink,
    DriverState,
    Value,
    check_value,
)
from app.drivers.simulator import DATAPOINTS, INITIAL_STATE, SimulatorDriver
from app.live import LiveHub, Point

POSITION = "living/blind/position-status"


class Recorder:
    def __init__(self) -> None:
        self.states: list[DriverState] = []
        self.values: list[tuple[str, Value]] = []

    def state_changed(self, state: DriverState, error: str | None = None) -> None:
        self.states.append(state)

    def value_lost(self, address: str) -> None: ...

    def value_absent(self, address: str) -> None: ...

    def value_reported(self, address: str, value: Value) -> None:
        self.values.append((address, value))

    def of(self, address: str) -> list[Value]:
        return [value for name, value in self.values if name == address]


def simulate(scenario: Callable[[SimulatorDriver, Recorder], Awaitable[None]]) -> None:
    async def run() -> None:
        sink = Recorder()
        driver = SimulatorDriver({}, sink, DATAPOINTS, delay=0.01, weather_interval=0.01)
        await driver.start()
        await scenario(driver, sink)
        await driver.stop()
        assert sink.states[-1] is DriverState.DISCONNECTED

    asyncio.run(run())


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(5):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.005)


def test_every_status_has_a_start_value_of_its_type() -> None:
    readable = {spec.address: spec for spec in DATAPOINTS if spec.readable}
    assert readable.keys() == INITIAL_STATE.keys()
    for address, value in INITIAL_STATE.items():
        assert check_value(readable[address].value_type, value) == value


def test_every_command_leads_to_a_status_report() -> None:
    async def scenario(driver: SimulatorDriver, sink: Recorder) -> None:
        for spec in DATAPOINTS:
            if not spec.writable or spec.address == "living/blind/stop":
                continue
            before = len([v for v in sink.values if v[0].endswith("-status")])
            await driver.write(spec.address, True if spec.unit is None else 20.0)
            await until(
                lambda n=before: len([v for v in sink.values if v[0].endswith("-status")]) > n  # type: ignore[misc]
            )

    simulate(scenario)


def test_blind_moves_in_steps_and_stops() -> None:
    async def scenario(driver: SimulatorDriver, sink: Recorder) -> None:
        await driver.write("living/blind/move", True)
        await until(lambda: 50.0 in sink.of(POSITION))
        await driver.write("living/blind/stop", True)
        await asyncio.sleep(0.05)
        stopped = sink.of(POSITION)[-1]
        await asyncio.sleep(0.05)
        assert sink.of(POSITION)[-1] == stopped
        await driver.write("living/blind/position", 25.0)
        await until(lambda: sink.of(POSITION)[-1] == 25.0)

    simulate(scenario)


def test_an_interruption_loses_commands_on_their_way() -> None:
    async def scenario(driver: SimulatorDriver, sink: Recorder) -> None:
        await driver.write("kitchen/light/switch", True)
        driver.interrupt()
        with pytest.raises(DriverError):
            await driver.write("kitchen/light/switch", True)
        driver.restore()
        await asyncio.sleep(0.05)
        assert sink.of("kitchen/light/switch-status") == []

    simulate(scenario)


class SilentDriver(Driver):
    """Connects, but its bus answers no read request."""

    read_interval = 0.02

    def __init__(self, sink: DriverSink) -> None:
        super().__init__({}, sink)
        self.reads: list[float] = []

    async def start(self) -> None:
        self.sink.state_changed(DriverState.CONNECTED)

    async def stop(self) -> None: ...

    async def list_datapoints(self) -> list[DatapointSpec]:
        return []

    async def read(self, address: str) -> None:
        self.reads.append(asyncio.get_running_loop().time())
        raise DriverError("no_answer")

    async def write(self, address: str, value: Value) -> None:
        raise DriverError("bus_says_no")


def test_hub_paces_reads_and_never_invents_a_value() -> None:
    async def run() -> None:
        hub = LiveHub()
        points = [
            Point(
                n,
                1,
                DatapointSpec(
                    f"a{n}", f"P{n}", DATAPOINTS[1].value_type, readable=True, writable=n == 0
                ),
            )
            for n in range(4)
        ]
        await hub.add_driver(1, "silent", "Silent", points, SilentDriver)
        driver = hub.driver(1)
        assert isinstance(driver, SilentDriver)
        await until(lambda: len(driver.reads) == 4)
        gaps = [b - a for a, b in zip(driver.reads, driver.reads[1:], strict=False)]
        assert min(gaps) >= 0.015
        subscription = hub.subscribe(Access(view=frozenset({0, 1})), "key")
        (message,) = hub.take_messages(subscription)
        datapoints = message["datapoints"]
        assert isinstance(datapoints, list)
        assert [(p["id"], p["state"], p["value"], p["writable"]) for p in datapoints] == [
            (0, "unknown", None, False),
            (1, "unknown", None, False),
        ]
        with pytest.raises(Exception, match="not_allowed"):
            await hub.write(subscription.access, 0, True)
        with pytest.raises(Exception, match="write_failed"):
            await hub.write(Access(everything=True), 0, True)
        # A foreign value wakes nobody and is never part of a message.
        run_sink = driver.sink
        run_sink.value_reported("a3", True)
        assert not subscription.wake.is_set()
        run_sink.value_reported("a1", True)
        (message,) = hub.take_messages(subscription)
        values = message["values"]
        assert isinstance(values, list)
        assert [value["id"] for value in values] == [1]
        await hub.stop()

    asyncio.run(run())
