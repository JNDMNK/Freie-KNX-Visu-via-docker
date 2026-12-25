"""What the measuring devices reported over time, for the diagrams.

Once a minute the current value of every measuring device counts as one sample, so an average
is right even if the bus reports only changes. Without a connection there are no samples and
the diagram has a gap. Samples are summed up in steps: ten minutes, which are kept for some
weeks, and an hour, which is kept for good.
"""

import asyncio
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, Engine, delete, event, func, inspect, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Mapper
from sqlalchemy.orm import Session as DbSession

from .drivers.base import DatapointSpec, ValueType
from .live import LiveHub, ReadingState
from .models import Datapoint, Device, DeviceBinding, History, utcnow

log = logging.getLogger(__name__)

FINE, HOUR, DAY = 10, 60, 24 * 60
FINE_KEPT = timedelta(days=40)
MEASURED = (ValueType.NUMBER, ValueType.PERCENT)
# A meter with one of these units only counts up, so its use matters and not its reading.
# None: a plain counter without a unit.
COUNTED = (None, "Wh", "kWh", "MWh", "VAh", "kVAh", "VARh", "kVARh", "J", "L", "m³")

type Span = Literal["day", "week", "year"]


def start_of(at: datetime, step: int) -> datetime:
    return at.replace(minute=at.minute - at.minute % step, second=0, microsecond=0)


@dataclass
class Sum:
    low: float
    high: float
    total: float
    samples: int
    last: float

    def add(self, value: float) -> None:
        self.low, self.high = min(self.low, value), max(self.high, value)
        self.total += value
        self.samples += 1
        self.last = value


class Recorder:
    def __init__(self, engine: Engine, hub: LiveHub) -> None:
        self._engine = engine
        self._hub = hub
        # Not stored yet, with what the datapoint was at that time.
        self._open: dict[tuple[int, datetime], tuple[DatapointSpec, Sum]] = {}

    def sample(self, now: datetime) -> None:
        start = start_of(now, FINE)
        if any(at != start for _, at in self._open):
            self.save()
        with DbSession(self._engine) as db:
            points = db.scalars(
                select(DeviceBinding.datapoint_id)
                .join(DeviceBinding.datapoint)
                .where(DeviceBinding.slot == "value", Datapoint.value_type.in_(MEASURED))
                .distinct()
            ).all()
        for point_id in points:
            found = self._hub.look(point_id)
            if found is None or found[1].state is not ReadingState.CURRENT:
                continue
            spec, reading = found
            value = float(reading.value or 0)
            before = self._open.get((point_id, start))
            if before and before[0] == spec:
                before[1].add(value)
            else:
                self._open[point_id, start] = spec, Sum(value, value, value, 1, value)

    def save(self) -> None:
        """Adds what was collected to what is stored, also in the middle of a step."""
        if not self._open:
            return
        with DbSession(self._engine) as db:
            for (point_id, at), (spec, collected) in self._open.items():
                found = self._hub.look(point_id)
                if found is None or found[0] != spec:
                    continue  # gone or changed meanwhile
                for step in (FINE, HOUR):
                    _add(db, point_id, step, start_of(at, step), collected)
                db.execute(
                    delete(History).where(
                        History.datapoint_id == point_id,
                        History.step == FINE,
                        History.at < at - FINE_KEPT,
                    )
                )
            db.commit()
        self._open.clear()

    async def run_forever(self) -> None:
        while True:
            now = utcnow()
            # In the middle of the minute, when schedules are done.
            await asyncio.sleep((90 - now.second) % 60 or 60)
            try:
                self.sample(utcnow())
            except Exception:
                log.exception("The history could not be written, trying again in a minute")


def _add(db: DbSession, point_id: int, step: int, at: datetime, collected: Sum) -> None:
    row = insert(History).values(datapoint_id=point_id, step=step, at=at, **vars(collected))
    new = row.excluded
    db.execute(
        row.on_conflict_do_update(
            index_elements=[History.datapoint_id, History.step, History.at],
            set_={
                "low": func.min(History.low, new.low),
                "high": func.max(History.high, new.high),
                "total": History.total + new.total,
                "samples": History.samples + new.samples,
                "last": new.last,
            },
        )
    )


@event.listens_for(Datapoint, "after_update")
def _forget(_mapper: Mapper[Any], connection: Connection, point: Datapoint) -> None:
    """Another address or data type: what was recorded so far was something else."""
    attributes = inspect(point).attrs
    if any(
        attributes[name].history.has_changes()
        for name in ("address", "value_type", "unit", "options")
    ):
        connection.execute(delete(History).where(History.datapoint_id == point.id))


@dataclass(frozen=True)
class Moment:
    """An average with its limits, or what a meter counted. None: nothing is known."""

    at: datetime
    value: float | None
    low: float | None = None
    high: float | None = None


@dataclass(frozen=True)
class Curve:
    counted: bool
    unit: str | None
    start: datetime
    end: datetime
    step: int  # minutes from one moment to the next
    moments: list[Moment]
    since: datetime | None  # the first record there is


def measured_point(device: Device) -> Datapoint | None:
    for binding in device.bindings:
        if binding.slot == "value" and binding.datapoint.value_type in MEASURED:
            return binding.datapoint
    return None


def _midnight(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time(), zone).astimezone(UTC)


def _days(span: Span, day: date) -> tuple[date, date]:
    """The first day and the one after the last."""
    if span == "day":
        return day, day + timedelta(days=1)
    if span == "week":
        monday = day - timedelta(days=day.weekday())
        return monday, monday + timedelta(days=7)
    return date(day.year, 1, 1), date(day.year + 1, 1, 1)


def curve(
    db: DbSession, device: Device, point: Datapoint, span: Span, day: date, zone: ZoneInfo
) -> Curve:
    first, after = _days(span, day)
    start, end = _midnight(first, zone), _midnight(after, zone)
    counted = device.kind == "meter" and point.unit in COUNTED

    def rows(step: int) -> Sequence[History]:
        return db.scalars(
            select(History)
            .where(
                History.datapoint_id == point.id,
                History.step == step,
                History.at >= start,
                History.at < end,
            )
            .order_by(History.at)
        ).all()

    if counted:
        borders = _borders(span, first, start, end, zone)
        step = HOUR if span == "day" else DAY
        moments = _used(_reading_before(db, point.id, start), rows(HOUR), borders)
    elif span == "year":
        step = DAY
        moments = _daily(rows(HOUR), zone)
    else:
        step = FINE if span == "day" else HOUR
        found = rows(step)
        if not found and step == FINE:  # so old that only hours are left
            step = HOUR
            found = rows(step)
        moments = [_moment(row.at, [row]) for row in found]
    since = db.scalar(
        select(func.min(History.at)).where(History.datapoint_id == point.id, History.step == HOUR)
    )
    return Curve(counted, point.unit, start, end, step, moments, since)


def _moment(at: datetime, rows: Sequence[History]) -> Moment:
    return Moment(
        at,
        sum(row.total for row in rows) / sum(row.samples for row in rows),
        min(row.low for row in rows),
        max(row.high for row in rows),
    )


def _daily(rows: Iterable[History], zone: ZoneInfo) -> list[Moment]:
    days: dict[date, list[History]] = {}
    for row in rows:
        days.setdefault(row.at.astimezone(zone).date(), []).append(row)
    return [_moment(_midnight(day, zone), found) for day, found in days.items()]


def _borders(
    span: Span, first: date, start: datetime, end: datetime, zone: ZoneInfo
) -> list[datetime]:
    """Where the bars begin: hours, days or months."""
    if span == "day":  # has 23 or 25 hours when the clocks change
        hours = (end - start) // timedelta(hours=1)
        return [start + timedelta(hours=n) for n in range(hours)]
    if span == "week":
        return [_midnight(first + timedelta(days=n), zone) for n in range(7)]
    return [_midnight(date(first.year, month, 1), zone) for month in range(1, 13)]


def _reading_before(db: DbSession, point_id: int, at: datetime) -> float | None:
    return db.scalar(
        select(History.last)
        .where(History.datapoint_id == point_id, History.step == HOUR, History.at < at)
        .order_by(History.at.desc())
        .limit(1)
    )


def _used(before: float | None, rows: Sequence[History], borders: list[datetime]) -> list[Moment]:
    """The difference between readings. A meter that starts over at zero counts from there."""
    used: list[float | None] = [None] * len(borders)
    index = 0
    for row in rows:
        while index + 1 < len(borders) and row.at >= borders[index + 1]:
            index += 1
        begin = row.low if before is None or row.last < before else before
        used[index] = (used[index] or 0) + max(0.0, row.last - begin)
        before = row.last
    return [Moment(at, value) for at, value in zip(borders, used, strict=True)]
