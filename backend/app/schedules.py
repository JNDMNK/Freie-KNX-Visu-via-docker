"""Commands at a time of day, at sunrise or at sunset.

What was missed stays missed: after a restart or without a connection nothing is sent later,
as nobody expects a blind to move then.
"""

import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from . import activity, place
from .access import Access
from .devices import KINDS, fixed_value
from .drivers.base import Value
from .live import LiveHub, WriteRefused
from .models import Device, DeviceBinding, Schedule, ScheduleAction, utcnow
from .place import Place
from .sun import sun_event

log = logging.getLogger(__name__)

DAY = 24 * 60
# A tick can come late when the computer is busy. Anything older was missed.
LATEST = timedelta(minutes=5)
# A clock that is set back further than this starts over instead of waiting.
SET_BACK = timedelta(hours=1)


def _clock(day: date, minute: int, where: Place) -> datetime:
    """A minute that does not exist when summer time begins comes an hour later, one that
    exists twice counts once."""
    return datetime.combine(day, time(minute // 60, minute % 60), where.zone)


def moment_on(schedule: Schedule, day: date, where: Place) -> datetime | None:
    """When it runs on this day, as a full minute. None: not on this day."""
    if day.weekday() not in schedule.days:
        return None
    if schedule.start == "time":
        moment = _clock(day, schedule.minute, where)
    else:
        if where.latitude is None or where.longitude is None:
            return None
        sun = sun_event(day, where.latitude, where.longitude, schedule.start == "sunrise")
        if sun is None:
            return None
        moment = sun + timedelta(minutes=schedule.offset)
        if schedule.earliest is not None:
            moment = max(moment, _clock(day, schedule.earliest, where))
        if schedule.latest is not None:
            moment = min(moment, _clock(day, schedule.latest, where))
    return moment.astimezone(UTC)


def _moments(schedule: Schedule, after: datetime, days: int, where: Place) -> list[datetime]:
    first = after.astimezone(where.zone).date() - timedelta(days=1)
    found = (moment_on(schedule, first + timedelta(days=n), where) for n in range(days + 2))
    return sorted(moment for moment in found if moment and moment > after)


def next_run(schedule: Schedule, after: datetime, where: Place) -> datetime | None:
    moments = _moments(schedule, after, 8, where) if schedule.enabled else []
    return moments[0] if moments else None


def is_due(schedule: Schedule, last: datetime, now: datetime, where: Place) -> bool:
    """Whether its time came after `last`, and not too long ago."""
    if not schedule.enabled:
        return False
    after = max(last, now - LATEST)
    return any(moment <= now for moment in _moments(schedule, after, 1, where))


def load_schedules(db: DbSession) -> Sequence[Schedule]:
    return db.scalars(
        select(Schedule)
        .options(
            selectinload(Schedule.actions)
            .joinedload(ScheduleAction.device)
            .selectinload(Device.bindings)
            .joinedload(DeviceBinding.datapoint)
        )
        .order_by(Schedule.name, Schedule.id)
    ).all()


def command_of(action: ScheduleAction) -> tuple[int, Value] | None:
    """The datapoint and the value, or None if the device cannot do this any more."""
    device = action.device
    for binding in device.bindings:
        if binding.slot == action.slot and KINDS[device.kind].slots[binding.slot].command:
            fixed = fixed_value(device, binding.slot, binding.datapoint.value_type)
            return binding.datapoint_id, action.value if fixed is None else fixed
    return None


async def run(engine: Engine, hub: LiveHub, schedule_id: int) -> str | None:
    """Sends everything the schedule holds. Returns the first problem."""
    with DbSession(engine) as db:
        schedule = db.get(Schedule, schedule_id)
        if schedule is None:
            return "not_found"
        name = schedule.name
        commands = [command_of(action) for action in schedule.actions]
    problem = None
    for command in commands:
        error: str | None = "device_changed"
        if command is not None:
            point_id, value = command
            try:
                await hub.write(Access(everything=True), point_id, value)
                error = None
            except WriteRefused as refused:
                error = str(refused)
            activity.record(engine, hub, name, point_id, value, error, source="schedule")
        problem = problem or error
    with DbSession(engine) as db:
        if schedule := db.get(Schedule, schedule_id):  # may be gone by now
            schedule.last_run_at, schedule.last_error = utcnow(), problem
            db.commit()
    return problem


class Scheduler:
    def __init__(self, engine: Engine, hub: LiveHub) -> None:
        self._engine = engine
        self._hub = hub
        self._last = utcnow()

    async def check(self, now: datetime) -> None:
        if now <= self._last:
            if self._last - now > SET_BACK:
                self._last = now
            return
        last, self._last = self._last, now
        with DbSession(self._engine) as db:
            where = place.read(db)
            due = [item.id for item in load_schedules(db) if is_due(item, last, now, where)]
        for schedule_id in due:
            await run(self._engine, self._hub, schedule_id)

    async def run_forever(self) -> None:
        while True:
            now = utcnow()
            # All moments are full minutes.
            await asyncio.sleep(60.05 - now.second - now.microsecond / 1_000_000)
            try:
                await self.check(utcnow())
            except Exception:
                log.exception("The schedules could not be checked, trying again in a minute")
