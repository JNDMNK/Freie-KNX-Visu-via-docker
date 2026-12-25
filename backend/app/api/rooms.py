"""Managing rooms and devices. Admins only."""

from collections.abc import Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from ..deps import DbDep, announce_change, get_admin
from ..device_suggestions import match_slots, suggest_devices
from ..devices import KINDS, check_slots
from ..driver_setup import find_driver
from ..drivers.base import ValueType
from ..knx_import import address_rooms, last_import, project_of
from ..models import Datapoint, Device, DeviceBinding, DriverInstance, FloorPlan, Space, View
from ..plans import drop_symbols
from .home import DeviceOut, SpaceOut, device_out, space_out

router = APIRouter(prefix="/admin", dependencies=[Depends(get_admin), Depends(announce_change)])

NEEDED = {"scene": "scene", "button": "press"}

type Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class SpaceIn(BaseModel):
    name: Name
    kind: Literal["building", "floor", "room"] | str = Field(max_length=32)
    parent_id: int | None = None
    hidden: bool = False


class DeviceIn(BaseModel):
    kind: str
    name: Name
    space_id: int | None = None
    favorite: bool = False
    hidden: bool = False
    confirm: bool = False
    inverted: bool = False
    number: int | None = Field(default=None, ge=1, le=64)
    slots: dict[str, int]
    source_id: str | None = Field(default=None, max_length=100)


class SlotOut(BaseModel):
    types: list[str]
    command: bool


class KindOut(BaseModel):
    category: str
    slots: dict[str, SlotOut]


class DatapointChoice(BaseModel):
    id: int
    name: str
    address: str
    value_type: str
    readable: bool
    writable: bool
    rooms: list[str] = []  # where the ETS project uses the address


class DeviceSetup(BaseModel):
    """Everything the page for rooms and devices needs."""

    kinds: dict[str, KindOut]
    spaces: list[SpaceOut]
    devices: list[DeviceOut]
    datapoints: list[DatapointChoice]


class SuggestionOut(BaseModel):
    kind: str
    name: str
    space_id: int | None
    slots: dict[str, int]
    source_id: str | None


class Order(BaseModel):
    ids: list[int] = Field(max_length=10_000)


def _spaces(db: DbSession) -> Sequence[Space]:
    return db.scalars(select(Space).order_by(Space.position, Space.id)).all()


def _devices(db: DbSession) -> Sequence[Device]:
    return db.scalars(select(Device).order_by(Device.position, Device.id)).all()


def _get[T: (Space, Device)](db: DbSession, model: type[T], item_id: int) -> T:
    item = db.get(model, item_id)
    if item is None:
        raise HTTPException(404, "not_found")
    return item


def _next_position(db: DbSession, model: type[Space] | type[Device]) -> int:
    return (db.scalar(select(func.max(model.position))) or 0) + 1


@router.get("/rooms")
def read_setup(db: DbDep) -> DeviceSetup:
    knx = find_driver(db, "knx")
    rooms = address_rooms(project_of(last_import(db, knx) if knx else None))
    return DeviceSetup(
        kinds={
            name: KindOut(
                category=kind.category,
                slots={
                    key: SlotOut(types=list(slot.types), command=slot.command)
                    for key, slot in kind.slots.items()
                },
            )
            for name, kind in KINDS.items()
        },
        spaces=[space_out(space) for space in _spaces(db)],
        devices=[device_out(device) for device in _devices(db)],
        datapoints=[
            DatapointChoice(
                id=point.id,
                name=point.name,
                address=point.address,
                value_type=point.value_type,
                readable=point.readable,
                writable=point.writable,
                rooms=rooms.get(point.address, []) if knx and point.driver_id == knx.id else [],
            )
            for point in db.scalars(select(Datapoint).order_by(Datapoint.name))
        ],
    )


# Spaces


def _fill_space(db: DbSession, space: Space, body: SpaceIn) -> None:
    above = body.parent_id
    while above is not None:
        parent = db.get(Space, above)
        if parent is None or parent is space:  # unknown, or inside itself
            raise HTTPException(422, "space_invalid")
        above = parent.parent_id
    space.name, space.kind = body.name, body.kind
    space.parent_id, space.hidden = body.parent_id, body.hidden


@router.post("/spaces", status_code=201)
def add_space(body: SpaceIn, db: DbDep) -> SpaceOut:
    space = Space(position=_next_position(db, Space))
    _fill_space(db, space, body)
    db.add(space)
    db.commit()
    return space_out(space)


@router.put("/spaces/order", status_code=204)
def order_spaces(body: Order, db: DbDep) -> None:
    reorder(_spaces(db), body.ids)
    db.commit()


@router.put("/spaces/{space_id}")
def change_space(space_id: int, body: SpaceIn, db: DbDep) -> SpaceOut:
    space = _get(db, Space, space_id)
    _fill_space(db, space, body)
    db.commit()
    return space_out(space)


@router.delete("/spaces/{space_id}", status_code=204)
def delete_space(space_id: int, db: DbDep) -> None:
    """Devices in it stay and have no room afterwards."""
    space = _get(db, Space, space_id)
    if db.scalar(select(Space.id).where(Space.parent_id == space_id).limit(1)):
        raise HTTPException(409, "space_not_empty")
    drop_symbols(db, "space_id", space_id)
    db.delete(space)
    db.commit()


def reorder[T: (Space, Device, FloorPlan, View)](items: Sequence[T], ids: list[int]) -> None:
    """The given ones swap their places among themselves; all others stay where they are."""
    chosen = {item.id: item for item in items if item.id in ids}
    if len(chosen) != len(ids):
        raise HTTPException(422, "not_found")
    queue = iter(ids)
    order = [chosen[next(queue)] if item.id in chosen else item for item in items]
    for position, item in enumerate(order, start=1):
        item.position = position


# Devices


def _fill_device(db: DbSession, device: Device, body: DeviceIn) -> None:
    if body.kind not in KINDS:
        raise HTTPException(422, "device_invalid")
    if body.space_id is not None and db.get(Space, body.space_id) is None:
        raise HTTPException(422, "space_invalid")
    if (body.kind == "scene") != (body.number is not None):
        raise HTTPException(422, "device_invalid")
    chosen = select(Datapoint).where(Datapoint.id.in_(body.slots.values()))
    points = {point.id: point for point in db.scalars(chosen)}
    needed = NEEDED.get(body.kind)
    if not check_slots(body.kind, body.slots, points) or (needed and needed not in body.slots):
        raise HTTPException(422, "device_invalid")
    for name in ("kind", "name", "space_id", "favorite", "hidden", "confirm", "inverted", "number"):
        setattr(device, name, getattr(body, name))
    if body.kind == "button" and points[body.slots["press"]].value_type == ValueType.TRIGGER:
        device.inverted = False  # there is only one thing to send
    old = {binding.slot: binding for binding in device.bindings}
    bindings = []
    for slot, point_id in body.slots.items():
        binding = old.get(slot) or DeviceBinding(slot=slot)
        binding.datapoint_id = point_id
        bindings.append(binding)
    device.bindings = bindings


@router.post("/devices", status_code=201)
def add_devices(body: list[DeviceIn], db: DbDep) -> list[DeviceOut]:
    """One device made by hand, or many accepted suggestions. All or none."""
    position = _next_position(db, Device)
    devices = []
    for offset, item in enumerate(body):
        device = Device(position=position + offset, source_id=item.source_id)
        _fill_device(db, device, item)
        db.add(device)
        devices.append(device)
    db.commit()
    return [device_out(device) for device in devices]


@router.put("/devices/order", status_code=204)
def order_devices(body: Order, db: DbDep) -> None:
    reorder(_devices(db), body.ids)
    db.commit()


@router.put("/devices/{device_id}")
def change_device(device_id: int, body: DeviceIn, db: DbDep) -> DeviceOut:
    device = _get(db, Device, device_id)
    _fill_device(db, device, body)
    db.commit()
    return device_out(device)


@router.delete("/devices/{device_id}", status_code=204)
def delete_device(device_id: int, db: DbDep) -> None:
    device = _get(db, Device, device_id)
    drop_symbols(db, "device_id", device_id)
    db.delete(device)
    db.commit()


@router.get("/suggestions")
def read_suggestions(db: DbDep) -> list[SuggestionOut]:
    knx = find_driver(db, "knx")
    points = db.scalars(
        select(Datapoint)
        .join(DriverInstance)
        .where(DriverInstance.enabled | (DriverInstance.type == "knx"))
        .order_by(Datapoint.id)
    ).all()
    suggestions = suggest_devices(
        points,
        used=set(db.scalars(select(DeviceBinding.datapoint_id))),
        spaces=_spaces(db),
        project=project_of(last_import(db, knx) if knx else None),
        known_sources={source for source in db.scalars(select(Device.source_id)) if source},
    )
    return [SuggestionOut.model_validate(vars(item)) for item in suggestions]


@router.get("/suggestions/slots")
def read_matching_slots(datapoint_id: int, kind: str, db: DbDep) -> dict[str, int]:
    """Datapoints that by their name belong to the given one, for example its status."""
    point = db.get(Datapoint, datapoint_id)
    if point is None or kind not in KINDS:
        raise HTTPException(404, "not_found")
    others = db.scalars(select(Datapoint).where(Datapoint.driver_id == point.driver_id)).all()
    return match_slots(point, others, kind)
