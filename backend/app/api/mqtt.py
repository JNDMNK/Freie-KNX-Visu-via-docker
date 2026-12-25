"""Setting up MQTT: the connection, the search for devices, and datapoints by hand."""

import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..deps import DbDep, HubDep, announce_change, get_admin
from ..driver_setup import find_driver, full_config, points_of, start_driver
from ..drivers.base import BOOLEAN_TYPES, DatapointSpec, DriverError, ValueType
from ..drivers.mqtt import collect
from ..drivers.mqtt_codec import MAX_PATH, MAX_TOPIC, VALUE_TYPES, address_of, check_topic
from ..live import LiveHub
from ..models import Datapoint, Device, DeviceBinding, DriverInstance
from ..mqtt_discovery import TOPIC, Found, find_devices
from ..secret_box import SecretBox
from .home import DeviceOut
from .rooms import DeviceIn, add_devices

router = APIRouter(prefix="/admin/mqtt", dependencies=[Depends(get_admin)])

HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]{0,251}[A-Za-z0-9])?")
SEARCH_SECONDS = 4.0
SEARCHED = ("#", "homeassistant/#")  # the second for brokers that do not allow everything
MAX_TOPICS_SHOWN = 1000
SAMPLE = 500

type Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class MqttSettings(BaseModel):
    host: Annotated[str, StringConstraints(strip_whitespace=True, max_length=253)]
    port: int = Field(default=1883, ge=1, le=65535)
    tls: bool = False
    username: str = Field(default="", max_length=200)


class MqttInput(MqttSettings):
    # Left out: keep what is stored.
    password: str | None = Field(default=None, max_length=500, repr=False)


class MqttStatus(BaseModel):
    enabled: bool
    settings: MqttSettings | None
    has_password: bool


class FoundOut(BaseModel):
    key: str
    kind: str
    name: str
    area: str | None
    slots: list[str]
    known: bool  # is a device already


class TopicOut(BaseModel):
    topic: str
    sample: str


class SearchResult(BaseModel):
    devices: list[FoundOut]
    topics: list[TopicOut]


class Chosen(BaseModel):
    key: str = Field(max_length=100)
    name: Name
    space_id: int | None = None


class MqttDatapointIn(BaseModel):
    name: Name
    topic: str = Field(max_length=MAX_TOPIC)
    path: str = Field(default="", max_length=MAX_PATH)
    value_type: ValueType
    unit: str = Field(default="", max_length=16)
    writable: bool
    on: str = Field(default="ON", max_length=100)
    off: str = Field(default="OFF", max_length=100)
    low: float = Field(default=0, allow_inf_nan=False)
    high: float = Field(default=100, allow_inf_nan=False)
    mired: bool = False


class MqttDatapointOut(MqttDatapointIn):
    id: int


def _status(instance: DriverInstance | None) -> MqttStatus:
    if instance is None:
        return MqttStatus(enabled=False, settings=None, has_password=False)
    settings = MqttSettings.model_validate(instance.config) if instance.config else None
    return MqttStatus(
        enabled=instance.enabled, settings=settings, has_password=instance.secrets is not None
    )


def _merge(
    body: MqttInput, instance: DriverInstance | None, box: SecretBox
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not HOST.fullmatch(body.host):
        raise HTTPException(422, "mqtt_host_invalid")
    settings = body.model_dump(mode="json", exclude={"password"})
    password = body.password
    if password is None and instance is not None and instance.secrets is not None:
        if (instance.config.get("host"), instance.config.get("port")) != (body.host, body.port):
            # Never hand a stored password to another server.
            raise HTTPException(422, "mqtt_password_again")
        stored = full_config(instance, box)
        if "secret_error" in stored:
            raise HTTPException(422, stored["secret_error"])
        password = stored.get("password")
    return settings, {"password": password} if password else {}


def _box(request: Request) -> SecretBox:
    box: SecretBox = request.app.state.secret_box
    return box


BoxDep = Annotated[SecretBox, Depends(_box)]


@router.get("")
def read_settings(db: DbDep) -> MqttStatus:
    return _status(find_driver(db, "mqtt"))


@router.put("")
async def save_settings(
    body: MqttInput, request: Request, db: DbDep, hub: HubDep, box: BoxDep
) -> MqttStatus:
    async with request.app.state.driver_lock:
        instance = find_driver(db, "mqtt")
        settings, secrets = _merge(body, instance, box)
        if instance is None:
            instance = DriverInstance(type="mqtt", name="MQTT")
            db.add(instance)
        instance.config = settings
        instance.secrets = box.seal(secrets) if secrets else None
        instance.enabled = True
        db.commit()
        await hub.remove_driver(instance.id)
        await start_driver(db, hub, box, instance)
        return _status(instance)


@router.delete("")
async def disconnect(request: Request, db: DbDep, hub: HubDep) -> MqttStatus:
    """Stop the connection. Settings, datapoints and devices stay."""
    async with request.app.state.driver_lock:
        instance = find_driver(db, "mqtt")
        if instance:
            instance.enabled = False
            db.commit()
            await hub.remove_driver(instance.id)
        return _status(instance)


@router.post("/test", status_code=204)
async def test_settings(body: MqttInput, db: DbDep, box: BoxDep) -> None:
    settings, secrets = _merge(body, find_driver(db, "mqtt"), box)
    db.close()
    try:
        await collect({**settings, **secrets}, (), 0)
    except DriverError as error:
        raise HTTPException(409, str(error)) from None


@router.post("/search")
async def search(request: Request, db: DbDep, box: BoxDep) -> SearchResult:
    """Listens for a moment. What it finds stays in memory until it is taken over."""
    instance = find_driver(db, "mqtt")
    if instance is None or not instance.enabled:
        raise HTTPException(409, "not_connected")
    config = full_config(instance, box)
    known = {source for source in db.scalars(select(Device.source_id)) if source}
    db.close()
    try:
        messages = await collect(config, SEARCHED, SEARCH_SECONDS)
    except DriverError as error:
        raise HTTPException(409, str(error)) from None
    found = find_devices(messages)
    request.app.state.mqtt_found = {device.key: device for device in found}
    topics = sorted(topic for topic in messages if not TOPIC.fullmatch(topic))
    return SearchResult(
        devices=[
            FoundOut(
                key=device.key,
                kind=device.kind,
                name=device.name,
                area=device.area,
                slots=list(device.slots),
                known=device.key in known,
            )
            for device in found
        ],
        topics=[
            TopicOut(topic=topic, sample=messages[topic][:SAMPLE].decode(errors="replace"))
            for topic in topics[:MAX_TOPICS_SHOWN]
        ],
    )


def _instance(db: DbSession) -> DriverInstance:
    instance = find_driver(db, "mqtt")
    if instance is None:
        raise HTTPException(409, "not_connected")
    return instance


def _publish(db: DbSession, hub: LiveHub, instance: DriverInstance) -> None:
    db.commit()
    hub.update_points(instance.id, points_of(instance))


@router.post("/devices", status_code=201, dependencies=[Depends(announce_change)])
async def take_over(
    body: Annotated[list[Chosen], Field(max_length=1000)],
    request: Request,
    db: DbDep,
    hub: HubDep,
) -> list[DeviceOut]:
    """Makes devices with all their datapoints from the last search. All or none."""
    found: dict[str, Found] = getattr(request.app.state, "mqtt_found", {})
    known = set(db.scalars(select(Device.source_id)))
    async with request.app.state.driver_lock:
        instance = _instance(db)
        devices = []
        for item in body:
            device = found.get(item.key)
            if device is None or item.key in known:
                raise HTTPException(409, "mqtt_search_again")
            slots = {
                slot: _store(db, instance, spec, item.name) for slot, spec in device.slots.items()
            }
            known.add(item.key)
            devices.append(
                DeviceIn(
                    kind=device.kind,
                    name=item.name,
                    space_id=item.space_id,
                    slots=slots,
                    source_id=device.key,
                )
            )
        created = add_devices(devices, db)
        _publish(db, hub, instance)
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


def _fill(point: Datapoint, body: MqttDatapointIn, instance: DriverInstance) -> None:
    try:
        topic = check_topic(body.topic)
    except ValueError as problem:
        raise HTTPException(422, str(problem)) from None
    trigger = body.value_type is ValueType.TRIGGER
    if body.value_type not in VALUE_TYPES or (trigger and not body.writable):
        raise HTTPException(422, "device_invalid")
    options: dict[str, Any] = {"topic": topic, "path": body.path.strip().strip(".")}
    if trigger:
        options["on"] = body.on
    elif body.value_type in BOOLEAN_TYPES:
        if body.on.casefold() == body.off.casefold():
            raise HTTPException(422, "mqtt_same_words")
        options |= {"on": body.on, "off": body.off}
    elif body.value_type is ValueType.PERCENT:
        if body.low == body.high:
            raise HTTPException(422, "mqtt_range_invalid")
        options |= {"low": body.low, "high": body.high}
    elif body.value_type is ValueType.KELVIN:
        options["mired"] = body.mired
    for key in ("availability", "available_if"):  # only the search knows these
        if point.options and key in point.options:
            options[key] = point.options[key]
    address = address_of(options, body.value_type, body.writable)
    if any(other.address == address and other is not point for other in instance.datapoints):
        raise HTTPException(409, "address_in_use")
    units = {ValueType.PERCENT: "%", ValueType.KELVIN: "K", ValueType.NUMBER: body.unit.strip()}
    point.address, point.name = address, body.name
    point.value_type = body.value_type
    point.unit = units.get(body.value_type) or None
    point.readable, point.writable = not body.writable, body.writable
    point.options = options


def _out(point: Datapoint) -> MqttDatapointOut:
    return MqttDatapointOut.model_validate(
        {
            **point.options,
            "id": point.id,
            "name": point.name,
            "value_type": point.value_type,
            "unit": point.unit or "",
            "writable": point.writable,
        }
    )


def _find(instance: DriverInstance, datapoint_id: int) -> Datapoint:
    for point in instance.datapoints:
        if point.id == datapoint_id:
            return point
    raise HTTPException(404, "not_found")


@router.get("/datapoints")
def read_datapoints(db: DbDep) -> list[MqttDatapointOut]:
    instance = find_driver(db, "mqtt")
    return [_out(point) for point in instance.datapoints] if instance else []


@router.post("/datapoints", status_code=201)
async def add_datapoint(
    body: MqttDatapointIn, request: Request, db: DbDep, hub: HubDep
) -> MqttDatapointOut:
    async with request.app.state.driver_lock:
        instance = _instance(db)
        point = Datapoint()
        _fill(point, body, instance)
        instance.datapoints.append(point)
        _publish(db, hub, instance)
        return _out(point)


@router.put("/datapoints/{datapoint_id}")
async def change_datapoint(
    datapoint_id: int, body: MqttDatapointIn, request: Request, db: DbDep, hub: HubDep
) -> MqttDatapointOut:
    async with request.app.state.driver_lock:
        instance = _instance(db)
        point = _find(instance, datapoint_id)
        used = db.scalar(
            select(DeviceBinding.slot).where(DeviceBinding.datapoint_id == point.id).limit(1)
        )
        if used and (point.value_type, point.writable) != (body.value_type, body.writable):
            raise HTTPException(409, "datapoint_in_use")
        _fill(point, body, instance)
        _publish(db, hub, instance)
        return _out(point)


@router.delete("/datapoints/{datapoint_id}", status_code=204)
async def delete_datapoint(datapoint_id: int, request: Request, db: DbDep, hub: HubDep) -> None:
    async with request.app.state.driver_lock:
        instance = _instance(db)
        used = select(DeviceBinding.datapoint_id).where(DeviceBinding.datapoint_id == datapoint_id)
        if db.scalar(used.limit(1)):
            raise HTTPException(409, "datapoint_in_use")
        instance.datapoints.remove(_find(instance, datapoint_id))
        _publish(db, hub, instance)
