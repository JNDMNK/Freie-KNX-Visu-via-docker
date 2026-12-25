"""Setting up the KNX connection. Admins only, and secrets go in but never out."""

import re
from dataclasses import asdict
from datetime import datetime
from ipaddress import IPv4Address
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..deps import DbDep, HubDep, get_admin
from ..driver_setup import find_driver, full_config, points_of, start_driver
from ..drivers.base import DriverError
from ..drivers.knx import (
    KnxDriver,
    check_connection,
    load_keyring,
    normalize_address,
    search_gateways,
)
from ..drivers.knx_dpt import codec_for
from ..live import LiveHub
from ..models import Datapoint, DeviceBinding, DriverInstance
from ..secret_box import SecretBox

router = APIRouter(prefix="/admin/knx", dependencies=[Depends(get_admin)])

MAX_KEYRING = 1_400_000  # base64 of about 1 MB
HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")


class KnxSettings(BaseModel):
    mode: Literal["tunnel_udp", "tunnel_tcp", "tunnel_secure", "routing", "routing_secure"]
    host: str | None = Field(default=None, max_length=253)
    port: int = Field(default=3671, ge=1, le=65535)
    route_back: bool = True
    individual_address: str | None = Field(
        default=None, pattern=r"^(1[0-5]|\d)\.(1[0-5]|\d)\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$"
    )
    multicast_group: IPv4Address = IPv4Address("224.0.23.12")


class KnxInput(KnxSettings):
    # Left out: keep what is stored.
    keyring: str | None = Field(default=None, max_length=MAX_KEYRING, repr=False)
    keyring_password: str | None = Field(default=None, max_length=256, repr=False)


class KnxStatus(BaseModel):
    enabled: bool
    settings: KnxSettings | None
    has_keyring: bool


class Gateway(BaseModel):
    name: str
    host: str
    port: int
    tunnel_udp: bool
    tunnel_tcp: bool
    tunnel_secure: bool
    routing: bool


class TelegramOut(BaseModel):
    number: int
    at: datetime
    outgoing: bool
    source: str
    address: str
    name: str | None
    kind: Literal["read", "write", "response"]
    value: bool | float | str | None
    unit: str | None
    raw: str


class DatapointIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    address: str = Field(max_length=20)
    dpt: str = Field(max_length=10)
    readable: bool
    writable: bool


class DatapointOut(DatapointIn):
    id: int


def _status(instance: DriverInstance | None) -> KnxStatus:
    if instance is None:
        return KnxStatus(enabled=False, settings=None, has_keyring=False)
    return KnxStatus(
        enabled=instance.enabled,
        settings=KnxSettings.model_validate(instance.config),
        has_keyring=instance.secrets is not None,
    )


def _merge(
    body: KnxInput, instance: DriverInstance | None, box: SecretBox
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Settings and secrets as they would be stored. Raises HTTPException."""
    settings = body.model_dump(mode="json", exclude={"keyring", "keyring_password"})
    settings["host"] = (body.host or "").strip() or None
    if body.mode.startswith("tunnel"):
        if settings["host"] is None:
            raise HTTPException(422, "knx_host_missing")
        if not HOST.fullmatch(settings["host"]):
            raise HTTPException(422, "knx_unknown_host")
    elif not body.multicast_group.is_multicast:
        raise HTTPException(422, "knx_multicast_invalid")

    if body.keyring is None:
        stored = full_config(instance, box) if instance else {}
        if "secret_error" in stored and body.mode.endswith("_secure"):
            raise HTTPException(422, stored["secret_error"])
        kept = {"keyring", "keyring_password"}
        secrets = {key: value for key, value in stored.items() if key in kept}
    else:
        secrets = {"keyring": body.keyring, "keyring_password": body.keyring_password or ""}
        try:
            load_keyring(body.keyring, secrets["keyring_password"])
        except DriverError as error:
            raise HTTPException(422, str(error)) from None
    if body.mode.endswith("_secure") and not secrets:
        raise HTTPException(422, "keyring_missing")
    return settings, secrets


def _box(request: Request) -> SecretBox:
    box: SecretBox = request.app.state.secret_box
    return box


BoxDep = Annotated[SecretBox, Depends(_box)]


@router.get("")
def read_settings(db: DbDep) -> KnxStatus:
    return _status(find_driver(db, "knx"))


@router.put("")
async def save_settings(
    body: KnxInput, request: Request, db: DbDep, hub: HubDep, box: BoxDep
) -> KnxStatus:
    async with request.app.state.driver_lock:
        instance = find_driver(db, "knx")
        settings, secrets = _merge(body, instance, box)
        if instance is None:
            instance = DriverInstance(type="knx", name="KNX")
            db.add(instance)
        instance.config = settings
        instance.secrets = box.seal(secrets) if secrets else None
        instance.enabled = True
        db.commit()
        await hub.remove_driver(instance.id)
        await start_driver(db, hub, box, instance)
        return _status(instance)


@router.delete("")
async def disconnect(request: Request, db: DbDep, hub: HubDep) -> KnxStatus:
    """Stop the connection. Settings and datapoints stay."""
    async with request.app.state.driver_lock:
        instance = find_driver(db, "knx")
        if instance:
            instance.enabled = False
            db.commit()
            await hub.remove_driver(instance.id)
        return _status(instance)


@router.post("/test", status_code=204)
async def test_settings(
    body: KnxInput, request: Request, db: DbDep, hub: HubDep, box: BoxDep
) -> None:
    async with request.app.state.driver_lock:
        instance = find_driver(db, "knx")
        settings, secrets = _merge(body, instance, box)
        running = instance is not None and hub.driver(instance.id) is not None
        if instance and running:
            # Our own connection may occupy the only free tunnel.
            await hub.remove_driver(instance.id)
        try:
            await check_connection({**settings, **secrets})
        except DriverError as error:
            raise HTTPException(409, str(error)) from None
        finally:
            if instance and running:
                await start_driver(db, hub, box, instance)


@router.post("/search")
async def search() -> list[Gateway]:
    try:
        return [Gateway.model_validate(gateway) for gateway in await search_gateways()]
    except DriverError as error:
        raise HTTPException(409, str(error)) from None


@router.get("/telegrams")
def read_telegrams(db: DbDep, hub: HubDep, after: int = 0) -> list[TelegramOut]:
    instance = find_driver(db, "knx")
    driver = hub.driver(instance.id) if instance else None
    if not isinstance(driver, KnxDriver):
        return []
    return [TelegramOut.model_validate(asdict(record)) for record in driver.telegrams(after)]


def _fill(point: Datapoint, body: DatapointIn, instance: DriverInstance) -> None:
    try:
        address = normalize_address(body.address)
    except ValueError:
        raise HTTPException(422, "invalid_address") from None
    if any(other.address == address and other is not point for other in instance.datapoints):
        raise HTTPException(409, "address_in_use")
    codec = codec_for(body.dpt)
    if codec is None:
        raise HTTPException(422, "dpt_unsupported")
    if not body.readable and not body.writable:
        raise HTTPException(422, "datapoint_unused")
    point.address = address
    point.name = body.name
    point.value_type = codec.value_type
    point.unit = codec.unit
    point.readable = body.readable
    point.writable = body.writable
    point.options = {"dpt": codec.dpt}


def _out(point: Datapoint) -> DatapointOut:
    return DatapointOut(
        id=point.id,
        name=point.name,
        address=point.address,
        dpt=str(point.options.get("dpt", "")),
        readable=point.readable,
        writable=point.writable,
    )


def _find(instance: DriverInstance, datapoint_id: int) -> Datapoint:
    for point in instance.datapoints:
        if point.id == datapoint_id:
            return point
    raise HTTPException(404, "not_found")


def knx_instance(db: DbSession) -> DriverInstance:
    """Datapoints may come before the connection is set up, so this creates it switched off."""
    instance = find_driver(db, "knx")
    if instance is None:
        config = KnxSettings(mode="tunnel_udp").model_dump(mode="json")
        instance = DriverInstance(type="knx", name="KNX", config=config, enabled=False)
        db.add(instance)
        db.flush()
    return instance


def publish(db: DbSession, hub: LiveHub, instance: DriverInstance) -> None:
    db.commit()
    hub.update_points(instance.id, points_of(instance))


@router.get("/datapoints")
def read_datapoints(db: DbDep) -> list[DatapointOut]:
    instance = find_driver(db, "knx")
    return [_out(point) for point in instance.datapoints] if instance else []


@router.post("/datapoints", status_code=201)
async def add_datapoint(
    body: DatapointIn, request: Request, db: DbDep, hub: HubDep
) -> DatapointOut:
    async with request.app.state.driver_lock:
        instance = knx_instance(db)
        point = Datapoint()
        _fill(point, body, instance)
        instance.datapoints.append(point)
        publish(db, hub, instance)
        return _out(point)


@router.put("/datapoints/{datapoint_id}")
async def change_datapoint(
    datapoint_id: int, body: DatapointIn, request: Request, db: DbDep, hub: HubDep
) -> DatapointOut:
    async with request.app.state.driver_lock:
        instance = knx_instance(db)
        point = _find(instance, datapoint_id)
        _fill(point, body, instance)
        publish(db, hub, instance)
        return _out(point)


@router.delete("/datapoints/{datapoint_id}", status_code=204)
async def delete_datapoint(datapoint_id: int, request: Request, db: DbDep, hub: HubDep) -> None:
    async with request.app.state.driver_lock:
        instance = knx_instance(db)
        used = select(DeviceBinding.datapoint_id).where(DeviceBinding.datapoint_id == datapoint_id)
        if db.scalar(used.limit(1)):
            raise HTTPException(409, "datapoint_in_use")
        instance.datapoints.remove(_find(instance, datapoint_id))
        publish(db, hub, instance)
