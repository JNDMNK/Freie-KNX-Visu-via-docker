"""Connects the configured drivers in the database with the live hub."""

import logging
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session as DbSession

from .drivers import DRIVER_TYPES
from .drivers.base import DatapointSpec, Driver, DriverSink, ValueType
from .live import LiveHub, Point
from .models import Datapoint, DriverInstance
from .secret_box import SecretBox, SecretsUnreadable

log = logging.getLogger(__name__)


class _SilentSink:
    """For asking a driver about its datapoints before it runs."""

    def state_changed(self, state: object, error: str | None = None) -> None: ...

    def value_reported(self, address: str, value: object) -> None: ...

    def value_lost(self, address: str) -> None: ...

    def value_absent(self, address: str) -> None: ...


def find_driver(db: DbSession, driver_type: str) -> DriverInstance | None:
    """There is at most one instance of each type."""
    return db.scalar(select(DriverInstance).where(DriverInstance.type == driver_type))


def full_config(instance: DriverInstance, box: SecretBox) -> dict[str, Any]:
    """Settings and decrypted secrets, for the driver only."""
    try:
        return {**instance.config, **box.open(instance.secrets)}
    except SecretsUnreadable:
        return {**instance.config, "secret_error": "secret_unreadable"}


def points_of(instance: DriverInstance) -> list[Point]:
    return [
        Point(
            id=row.id,
            driver_id=instance.id,
            spec=DatapointSpec(
                address=row.address,
                name=row.name,
                value_type=ValueType(row.value_type),
                unit=row.unit,
                readable=row.readable,
                writable=row.writable,
                options=dict(row.options),
            ),
        )
        for row in instance.datapoints
    ]


def sync_datapoints(instance: DriverInstance, specs: list[DatapointSpec]) -> None:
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
        point.options = dict(spec.options)


async def start_driver(
    db: DbSession, hub: LiveHub, box: SecretBox, instance: DriverInstance
) -> None:
    driver_type = DRIVER_TYPES[instance.type]
    config = full_config(instance, box)
    sync_datapoints(instance, await driver_type(config, _SilentSink()).list_datapoints())
    db.commit()
    points = points_of(instance)

    def factory(sink: DriverSink) -> Driver:
        return driver_type(config, sink, [point.spec for point in points])

    await hub.add_driver(instance.id, instance.type, instance.name, points, factory)


async def start_enabled(engine: Engine, hub: LiveHub, box: SecretBox) -> None:
    with DbSession(engine) as db:
        for instance in db.scalars(select(DriverInstance).where(DriverInstance.enabled)).all():
            try:
                await start_driver(db, hub, box, instance)
            except Exception:
                # One broken driver must not keep the admin out of the app.
                log.exception("Driver %s did not start", instance.id)
                db.rollback()


async def set_simulator_enabled(db: DbSession, hub: LiveHub, box: SecretBox, enabled: bool) -> None:
    instance = find_driver(db, "simulator")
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
        await start_driver(db, hub, box, instance)
    else:
        await hub.remove_driver(instance.id)
