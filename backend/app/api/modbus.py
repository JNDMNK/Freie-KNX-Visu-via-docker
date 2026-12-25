"""Setting up Modbus TCP: the devices, the values they offer, and single registers by hand."""

import asyncio
import secrets
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..deps import DbDep, HubDep, announce_change, get_admin
from ..driver_setup import find_driver, points_of, start_driver
from ..drivers.base import ValueType
from ..drivers.modbus import ModbusDriver
from ..drivers.modbus_client import ModbusClient, ModbusError
from ..drivers.modbus_codec import address_of, size_of
from ..live import LiveHub
from ..modbus_devices import find_values
from ..models import Datapoint, DeviceBinding, DriverInstance
from .found import ChosenDevices, FoundOut, Name, found_out, take_devices
from .home import DeviceOut
from .mqtt import HOST, BoxDep

router = APIRouter(prefix="/admin/modbus", dependencies=[Depends(get_admin)])

TYPE = "modbus"
MAX_DEVICES = 30


class ConnectionIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    # sunspec: inverters, for example from Fronius. other: only registers by hand.
    kind: Literal["sunspec", "janitza", "other"]
    host: Annotated[str, StringConstraints(strip_whitespace=True, max_length=253)]
    port: int = Field(default=502, ge=1, le=65535)
    unit: int = Field(default=1, ge=0, le=255)


class ConnectionOut(ConnectionIn):
    id: str
    # Not known until the device was asked for the first time.
    connected: bool | None
    problem: str | None


class RegisterIn(BaseModel):
    name: Name
    device: str = Field(max_length=20)
    unit: int = Field(ge=0, le=255)
    function: Literal[3, 4] = 3
    register_number: int = Field(ge=0, le=65535)
    type: Literal["int16", "uint16", "int32", "uint32", "int64", "uint64", "float32", "float64"]
    swapped: bool = False
    factor: float = Field(default=1, allow_inf_nan=False)
    measure: str = Field(default="", max_length=16)


class RegisterOut(RegisterIn):
    id: int


def _devices(instance: DriverInstance | None) -> list[dict[str, Any]]:
    return list(instance.config.get("devices", [])) if instance else []


def _driver(hub: LiveHub, instance: DriverInstance | None) -> ModbusDriver | None:
    driver = hub.driver(instance.id) if instance else None
    return driver if isinstance(driver, ModbusDriver) else None


def _instance(db: DbSession) -> DriverInstance:
    instance = find_driver(db, TYPE)
    if instance is None:
        raise HTTPException(409, "not_connected")
    return instance


@router.get("")
def read_connections(db: DbDep, hub: HubDep) -> list[ConnectionOut]:
    instance = find_driver(db, TYPE)
    driver = _driver(hub, instance)
    return [
        ConnectionOut(
            **device,
            connected=driver.alive.get(device["id"]) if driver else None,
            problem=driver.problems.get(device["id"]) if driver else None,
        )
        for device in _devices(instance)
    ]


async def _save(
    devices: list[dict[str, Any]],
    instance: DriverInstance | None,
    db: DbSession,
    hub: LiveHub,
    box: BoxDep,
) -> None:
    if instance is None:
        instance = DriverInstance(type=TYPE, name="Modbus")
        db.add(instance)
    instance.config = {"devices": devices}
    instance.enabled = bool(devices)
    db.commit()
    await hub.remove_driver(instance.id)
    if devices:
        await start_driver(db, hub, box, instance)


def _checked(body: ConnectionIn) -> dict[str, Any]:
    if not HOST.fullmatch(body.host):
        raise HTTPException(422, "modbus_host_invalid")
    return body.model_dump()


@router.post("/connections", status_code=201)
async def add_connection(
    body: ConnectionIn, request: Request, db: DbDep, hub: HubDep, box: BoxDep
) -> None:
    async with request.app.state.driver_lock:
        instance = find_driver(db, TYPE)
        devices = _devices(instance)
        if len(devices) >= MAX_DEVICES:
            raise HTTPException(409, "modbus_too_many")
        await _save(
            [*devices, {"id": secrets.token_hex(4), **_checked(body)}], instance, db, hub, box
        )


def _known(devices: list[dict[str, Any]], key: str) -> dict[str, Any]:
    for device in devices:
        if device["id"] == key:
            return device
    raise HTTPException(404, "not_found")


@router.put("/connections/{key}", status_code=204)
async def change_connection(
    key: str, body: ConnectionIn, request: Request, db: DbDep, hub: HubDep, box: BoxDep
) -> None:
    async with request.app.state.driver_lock:
        instance = _instance(db)
        devices = _devices(instance)
        old = _known(devices, key)
        new = {"id": key, **_checked(body)}
        in_use = any(point.options["device"] == key for point in instance.datapoints)
        if in_use and (old["kind"], old["unit"]) != (new["kind"], new["unit"]):
            # The values that were chosen belong to this unit of this kind.
            raise HTTPException(409, "modbus_in_use")
        await _save(
            [new if device is old else device for device in devices], instance, db, hub, box
        )


@router.delete("/connections/{key}", status_code=204)
async def remove_connection(
    key: str, request: Request, db: DbDep, hub: HubDep, box: BoxDep
) -> None:
    async with request.app.state.driver_lock:
        instance = _instance(db)
        devices = _devices(instance)
        gone = _known(devices, key)
        points = [point for point in instance.datapoints if point.options["device"] == key]
        if _used(db, [point.id for point in points]):
            raise HTTPException(409, "modbus_in_use")
        for point in points:
            instance.datapoints.remove(point)
        await _save([device for device in devices if device is not gone], instance, db, hub, box)


def _used(db: DbSession, points: list[int]) -> bool:
    query = (
        select(DeviceBinding.datapoint_id).where(DeviceBinding.datapoint_id.in_(points)).limit(1)
    )
    return db.scalar(query) is not None


@router.post("/test")
async def test_connection(body: ConnectionIn, db: DbDep, hub: HubDep) -> int:
    """How many values the device offers by itself."""
    device = {"id": "", **_checked(body)}
    driver = _driver(hub, find_driver(db, TYPE))
    db.close()
    client = driver.shared_client(body.host, body.port) if driver else None
    own = client or ModbusClient(body.host, body.port)
    try:
        await own.connect()
        return len(await find_values(own, device))
    except ModbusError as error:
        raise HTTPException(409, str(error)) from None
    finally:
        if client is None:
            own.close()


@router.post("/search")
async def search(request: Request, db: DbDep, hub: HubDep) -> list[FoundOut]:
    """What all devices offer right now. It stays in memory until it is taken over."""
    instance = find_driver(db, TYPE)
    driver = _driver(hub, instance)
    if driver is None:
        raise HTTPException(409, "not_connected")
    db.close()
    answers = await asyncio.gather(
        *(
            find_values(driver.client(device["host"], device["port"]), device)
            for device in driver.devices
        ),
        return_exceptions=True,
    )
    found = []
    problems = []
    for answer in answers:
        if isinstance(answer, ModbusError):
            problems.append(str(answer))
        elif isinstance(answer, BaseException):
            raise answer
        else:
            found += answer
    if problems and not found:
        raise HTTPException(409, problems[0])
    request.app.state.modbus_found = {value.key: value for value in found}
    return found_out(found, db)


@router.post("/devices", status_code=201, dependencies=[Depends(announce_change)])
async def take_over(
    body: ChosenDevices, request: Request, db: DbDep, hub: HubDep
) -> list[DeviceOut]:
    found = getattr(request.app.state, "modbus_found", {})
    async with request.app.state.driver_lock:
        return take_devices(body, found, _instance(db), db, hub)


def _fill(point: Datapoint, body: RegisterIn, instance: DriverInstance) -> None:
    _known(_devices(instance), body.device)
    if body.register_number + size_of(body.type) > 0x10000:
        raise HTTPException(422, "modbus_register_invalid")
    options = {
        "device": body.device,
        "unit": body.unit,
        "function": body.function,
        "register": body.register_number,
        "type": body.type,
        "swapped": body.swapped,
        "factor": body.factor,
    }
    address = address_of(options)
    if any(other.address == address and other is not point for other in instance.datapoints):
        raise HTTPException(409, "address_in_use")
    point.address, point.name, point.options = address, body.name, options
    point.value_type, point.unit = ValueType.NUMBER, body.measure.strip() or None
    point.readable, point.writable = True, False


def _out(point: Datapoint) -> RegisterOut:
    options = point.options
    return RegisterOut.model_validate(
        {
            **options,
            "id": point.id,
            "name": point.name,
            "register_number": options["register"],
            "measure": point.unit or "",
        }
    )


def _find(instance: DriverInstance, datapoint_id: int) -> Datapoint:
    for point in instance.datapoints:
        if point.id == datapoint_id and "register" in point.options:
            return point
    raise HTTPException(404, "not_found")


@router.get("/registers")
def read_registers(db: DbDep) -> list[RegisterOut]:
    instance = find_driver(db, TYPE)
    points = instance.datapoints if instance else []
    return [_out(point) for point in points if "register" in point.options]


def _publish(db: DbSession, hub: LiveHub, instance: DriverInstance) -> None:
    db.commit()
    hub.update_points(instance.id, points_of(instance))


@router.post("/registers", status_code=201)
async def add_register(body: RegisterIn, request: Request, db: DbDep, hub: HubDep) -> RegisterOut:
    async with request.app.state.driver_lock:
        instance = _instance(db)
        point = Datapoint()
        _fill(point, body, instance)
        instance.datapoints.append(point)
        _publish(db, hub, instance)
        return _out(point)


@router.put("/registers/{datapoint_id}")
async def change_register(
    datapoint_id: int, body: RegisterIn, request: Request, db: DbDep, hub: HubDep
) -> RegisterOut:
    async with request.app.state.driver_lock:
        instance = _instance(db)
        point = _find(instance, datapoint_id)
        _fill(point, body, instance)
        _publish(db, hub, instance)
        return _out(point)


@router.delete("/registers/{datapoint_id}", status_code=204)
async def delete_register(datapoint_id: int, request: Request, db: DbDep, hub: HubDep) -> None:
    async with request.app.state.driver_lock:
        instance = _instance(db)
        point = _find(instance, datapoint_id)
        if _used(db, [point.id]):
            raise HTTPException(409, "datapoint_in_use")
        instance.datapoints.remove(point)
        _publish(db, hub, instance)
