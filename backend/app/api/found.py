"""Taking over devices that a search in another system found."""

from collections.abc import Iterable, Mapping
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..driver_setup import points_of
from ..drivers.base import DatapointSpec
from ..found_devices import Found
from ..live import LiveHub
from ..models import Datapoint, Device, DriverInstance
from .home import DeviceOut
from .rooms import DeviceIn, add_devices

type Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class FoundOut(BaseModel):
    key: str
    kind: str
    name: str
    area: str | None
    slots: list[str]
    known: bool  # is a device already


class Chosen(BaseModel):
    key: str = Field(max_length=100)
    name: Name
    space_id: int | None = None


type ChosenDevices = Annotated[list[Chosen], Field(max_length=1000)]


def found_out(found: Iterable[Found], db: DbSession) -> list[FoundOut]:
    known = set(db.scalars(select(Device.source_id)))
    return [
        FoundOut(
            key=device.key,
            kind=device.kind,
            name=device.name,
            area=device.area,
            slots=list(device.slots),
            known=device.key in known,
        )
        for device in found
    ]


def take_devices(
    chosen: list[Chosen],
    found: Mapping[str, Found],
    instance: DriverInstance,
    db: DbSession,
    hub: LiveHub,
) -> list[DeviceOut]:
    """Makes devices with all their datapoints from the last search. All or none."""
    known = set(db.scalars(select(Device.source_id)))
    devices = []
    for item in chosen:
        device = found.get(item.key)
        if device is None or item.key in known:
            raise HTTPException(409, "search_again")
        known.add(item.key)
        devices.append(
            DeviceIn(
                kind=device.kind,
                name=item.name,
                space_id=item.space_id,
                slots={
                    slot: _store(db, instance, spec, item.name)
                    for slot, spec in device.slots.items()
                },
                source_id=device.key,
            )
        )
    created = add_devices(devices, db)
    db.commit()
    hub.update_points(instance.id, points_of(instance))
    return created


def _store(db: DbSession, instance: DriverInstance, spec: DatapointSpec, name: str) -> int:
    """The same datapoint again if it exists. Two may read the same field differently."""
    address, number = spec.address, 1
    points = {point.address: point for point in instance.datapoints}
    while (point := points.get(address)) is not None:
        if (point.value_type, point.unit, point.options) == (
            spec.value_type,
            spec.unit,
            spec.options,
        ):
            return point.id
        number += 1
        address = f"{spec.address} ({number})"
    point = Datapoint(
        address=address,
        name=name,
        value_type=spec.value_type,
        unit=spec.unit,
        readable=spec.readable,
        writable=spec.writable,
        options=dict(spec.options),
    )
    instance.datapoints.append(point)
    db.flush()
    return point.id
