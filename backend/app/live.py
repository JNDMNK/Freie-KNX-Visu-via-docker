"""Live values and the running drivers. One hub per process, used from the event loop only.

Values live in memory: after a restart they are unknown until the bus reports them again,
so an old value can never look current.
"""

import asyncio
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from .access import Access
from .drivers.base import (
    Driver,
    DriverError,
    DriverSink,
    DriverState,
    Value,
    ValueType,
    check_value,
)
from .models import utcnow

log = logging.getLogger(__name__)

WRITE_TIMEOUT = 5.0


@dataclass(frozen=True)
class Point:
    id: int
    driver_id: int
    address: str
    name: str
    value_type: ValueType
    unit: str | None
    readable: bool
    writable: bool


class ReadingState(StrEnum):
    UNKNOWN = "unknown"  # nothing reported since the start
    CURRENT = "current"
    STALE = "stale"  # the connection was lost after this report


@dataclass(frozen=True)
class Reading:
    value: Value | None = None
    state: ReadingState = ReadingState.UNKNOWN
    reported_at: datetime | None = None


class WriteRefused(Exception):
    """Carries an error code for the user. The command was not and will not be sent."""


@dataclass(eq=False)
class Subscription:
    """What one open browser connection still has to be told.

    Only the ids of changed datapoints are kept, so a slow connection skips
    intermediate values instead of filling the memory.
    """

    access: Access
    session_key: str
    resync: bool = True
    drivers_changed: bool = False
    changed: set[int] = field(default_factory=set)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    ended: asyncio.Event = field(default_factory=asyncio.Event)

    def __post_init__(self) -> None:
        self.wake.set()

    def set_access(self, access: Access) -> None:
        if access != self.access:
            self.access = access
            self.resync = True
            self.wake.set()


class _Run:
    """One running driver and the sink it reports to."""

    def __init__(self, hub: LiveHub, driver_id: int, name: str, points: Iterable[Point]) -> None:
        self.hub = hub
        self.id = driver_id
        self.name = name
        self.points = {point.address: point for point in points}
        self.state = DriverState.DISCONNECTED
        self.driver: Driver | None = None
        self.reader: asyncio.Task[None] | None = None

    def state_changed(self, state: DriverState) -> None:
        if state is self.state:
            return
        self.state = state
        if self.reader:
            self.reader.cancel()
            self.reader = None
        if state is DriverState.CONNECTED:
            self.reader = asyncio.create_task(self._read_all())
        else:
            self.hub._mark_stale(self.points.values())
        self.hub._drivers_changed()

    def value_reported(self, address: str, value: Value) -> None:
        point = self.points.get(address)
        if point and point.readable and self.state is DriverState.CONNECTED:
            self.hub._store(point, Reading(value, ReadingState.CURRENT, utcnow()))

    async def _read_all(self) -> None:
        assert self.driver  # noqa: S101 - set before the driver starts
        for point in self.points.values():
            if not point.readable:
                continue
            try:
                await self.driver.read(point.address)
            except DriverError, TimeoutError:
                log.warning("Driver %s could not read datapoint %s", self.id, point.id)
            await asyncio.sleep(self.driver.read_interval)


class LiveHub:
    def __init__(self) -> None:
        self._runs: dict[int, _Run] = {}
        self._points: dict[int, Point] = {}
        self._readings: dict[int, Reading] = {}
        self._subscriptions: set[Subscription] = set()

    async def add_driver(
        self,
        driver_id: int,
        name: str,
        points: Iterable[Point],
        factory: Callable[[DriverSink], Driver],
    ) -> None:
        run = _Run(self, driver_id, name, points)
        run.driver = factory(run)
        self._runs[driver_id] = run
        for point in run.points.values():
            self._points[point.id] = point
            self._readings[point.id] = Reading()
        self._resync_all()
        await run.driver.start()

    async def remove_driver(self, driver_id: int) -> None:
        run = self._runs.pop(driver_id, None)
        if run is None:
            return
        if run.driver:
            await run.driver.stop()
        run.state_changed(DriverState.DISCONNECTED)
        for point in run.points.values():
            self._points.pop(point.id, None)
            self._readings.pop(point.id, None)
        self._resync_all()

    async def stop(self) -> None:
        for driver_id in list(self._runs):
            await self.remove_driver(driver_id)

    def driver(self, driver_id: int) -> Driver | None:
        run = self._runs.get(driver_id)
        return run.driver if run else None

    def driver_state(self, driver_id: int) -> DriverState:
        run = self._runs.get(driver_id)
        return run.state if run else DriverState.DISCONNECTED

    async def write(self, access: Access, point_id: int, value: object) -> None:
        """Send a command now or refuse it. Never changes a reading: only the bus does."""
        point = self._points.get(point_id)
        # The same answer for both, so foreign ids cannot be probed.
        if point is None or not access.can_operate(point_id):
            raise WriteRefused("not_allowed")
        if not point.writable:
            raise WriteRefused("not_writable")
        try:
            checked = check_value(point.value_type, value)
        except ValueError:
            raise WriteRefused("invalid_value") from None
        run = self._runs[point.driver_id]
        if run.driver is None or run.state is not DriverState.CONNECTED:
            raise WriteRefused("not_connected")
        try:
            async with asyncio.timeout(WRITE_TIMEOUT):
                await run.driver.write(point.address, checked)
        except (DriverError, TimeoutError) as error:
            raise WriteRefused("write_failed") from error

    def subscribe(self, access: Access, session_key: str) -> Subscription:
        subscription = Subscription(access, session_key)
        self._subscriptions.add(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        self._subscriptions.discard(subscription)

    def end_session(self, session_key: str) -> None:
        """Signed out: close the live connections of this session as well."""
        for subscription in self._subscriptions:
            if subscription.session_key == session_key:
                subscription.ended.set()

    def take_messages(self, subscription: Subscription) -> list[dict[str, object]]:
        """Everything this connection may and must know, and nothing else."""
        access = subscription.access
        subscription.wake.clear()
        changed, subscription.changed = subscription.changed, set()
        messages: list[dict[str, object]] = []
        if subscription.resync:
            messages.append(
                {
                    "type": "snapshot",
                    "drivers": self._driver_list(access),
                    "datapoints": [
                        {
                            "id": point.id,
                            "driver_id": point.driver_id,
                            "name": point.name,
                            "value_type": point.value_type,
                            "unit": point.unit,
                            "readable": point.readable,
                            "writable": point.writable and access.can_operate(point.id),
                            **self._reading(point.id),
                        }
                        for point in self._points.values()
                        if access.can_view(point.id)
                    ],
                }
            )
        else:
            if subscription.drivers_changed:
                messages.append({"type": "drivers", "drivers": self._driver_list(access)})
            values = [
                {"id": point_id, **self._reading(point_id)}
                for point_id in sorted(changed)
                if point_id in self._readings and access.can_view(point_id)
            ]
            if values:
                messages.append({"type": "values", "values": values})
        subscription.resync = subscription.drivers_changed = False
        return messages

    def _driver_list(self, access: Access) -> list[dict[str, object]]:
        return [
            {"id": run.id, "name": run.name, "state": run.state}
            for run in self._runs.values()
            if access.everything or any(access.can_view(point.id) for point in run.points.values())
        ]

    def _reading(self, point_id: int) -> dict[str, object]:
        reading = self._readings[point_id]
        return {
            "value": reading.value,
            "state": reading.state,
            "reported_at": reading.reported_at.isoformat() if reading.reported_at else None,
        }

    def _store(self, point: Point, reading: Reading) -> None:
        self._readings[point.id] = reading
        for subscription in self._subscriptions:
            if subscription.access.can_view(point.id):
                subscription.changed.add(point.id)
                subscription.wake.set()

    def _mark_stale(self, points: Iterable[Point]) -> None:
        for point in points:
            reading = self._readings.get(point.id)
            if reading and reading.state is ReadingState.CURRENT:
                self._store(point, Reading(reading.value, ReadingState.STALE, reading.reported_at))

    def _drivers_changed(self) -> None:
        for subscription in self._subscriptions:
            subscription.drivers_changed = True
            subscription.wake.set()

    def _resync_all(self) -> None:
        for subscription in self._subscriptions:
            subscription.resync = True
            subscription.wake.set()
