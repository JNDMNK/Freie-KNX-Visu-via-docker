"""Connects the configured drivers in the database with the live hub."""

import logging

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session as DbSession

from .drivers import DRIVER_TYPES
from .drivers.base import DatapointSpec, Driver, DriverSink, ValueType
from .live import LiveHub, Point
from .models import Datapoint, DriverInstance

log = logging.getLogger(__name__)


class _SilentSink:
    """For asking a driver about its datapoints before it runs."""

    def state_changed(self, state: object) -> None: ...

    def value_reported(self, address: str, value: object) -> None: ...


def sync_datapoints(db: DbSession, instance: DriverInstance, specs: list[DatapointSpec]) -> None:
    """Add and update by address. Ids stay, and nothing is deleted, as devices refer to them."""
    known = {point.address: point for point in instance.datapoints}
    for spec in specs:
        point = known.get(spec.address)
        if point is None:
            point = Datapoint(address=spec.address, name=spec.name)
            instance.datapoints.append(point)
        point.value_type = spec.value_type
        point.unit = spec.unit
        point.readable = spec.readable
        point.writable = spec.writable


async def start_driver(db: DbSession, hub: LiveHub, instance: DriverInstance) -> None:
    driver_type = DRIVER_TYPES[instance.type]
    config = dict(instance.config)
    specs = await driver_type(config, _SilentSink()).list_datapoints()
    sync_datapoints(db, instance, specs)
    db.commit()
    points = [
        Point(
            id=row.id,
            driver_id=instance.id,
            address=row.address,
            name=row.name,
            value_type=ValueType(row.value_type),
            unit=row.unit,
            readable=row.readable,
            writable=row.writable,
        )
        for row in instance.datapoints
    ]

    def factory(sink: DriverSink) -> Driver:
        return driver_type(config, sink)

    await hub.add_driver(instance.id, instance.name, points, factory)


async def start_enabled(engine: Engine, hub: LiveHub) -> None:
    with DbSession(engine) as db:
        for instance in db.scalars(select(DriverInstance).where(DriverInstance.enabled)).all():
            try:
                await start_driver(db, hub, instance)
            except Exception:
                # One broken driver must not keep the admin out of the app.
                log.exception("Driver %s did not start", instance.id)
                db.rollback()


def find_simulator(db: DbSession) -> DriverInstance | None:
    return db.scalar(select(DriverInstance).where(DriverInstance.type == "simulator"))


async def set_simulator_enabled(db: DbSession, hub: LiveHub, enabled: bool) -> None:
    instance = find_simulator(db)
    if instance is None:
        if not enabled:
            return
        instance = DriverInstance(type="simulator", name="Simulator", config={}, enabled=False)
        db.add(instance)
    changed = instance.enabled != enabled
    instance.enabled = enabled
    db.commit()
    if not changed:
        return
    if enabled:
        await start_driver(db, hub, instance)
    else:
        await hub.remove_driver(instance.id)
