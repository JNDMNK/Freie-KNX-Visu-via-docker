"""Setting up Home Assistant: the connection and choosing devices."""

from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..deps import DbDep, HubDep, announce_change, get_admin
from ..driver_setup import find_driver, full_config, start_driver
from ..drivers.base import DriverError
from ..drivers.home_assistant import ask_once
from ..home_assistant_devices import find_devices
from ..models import DriverInstance
from ..secret_box import SecretBox
from .found import ChosenDevices, FoundOut, found_out, take_devices
from .home import DeviceOut
from .mqtt import HOST, BoxDep

router = APIRouter(prefix="/admin/home-assistant", dependencies=[Depends(get_admin)])

TYPE = "home_assistant"
QUESTIONS = (
    "get_states",
    "config/entity_registry/list",
    "config/device_registry/list",
    "config/area_registry/list",
)


class HomeAssistantInput(BaseModel):
    url: str = Field(max_length=300)
    # Left out: keep what is stored.
    token: str | None = Field(default=None, max_length=2000, repr=False)


class HomeAssistantStatus(BaseModel):
    enabled: bool
    url: str | None
    has_token: bool


def _status(instance: DriverInstance | None) -> HomeAssistantStatus:
    if instance is None:
        return HomeAssistantStatus(enabled=False, url=None, has_token=False)
    config = instance.config
    host = f"[{config['host']}]" if ":" in config["host"] else config["host"]
    return HomeAssistantStatus(
        enabled=instance.enabled,
        url=f"{'https' if config['tls'] else 'http'}://{host}:{config['port']}",
        has_token=instance.secrets is not None,
    )


def parse_url(text: str) -> dict[str, Any]:
    """What people copy from the address bar, or just the IP address."""
    text = text.strip()
    plain = "://" not in text
    try:
        parts = urlsplit(f"http://{text}" if plain else text)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        raise HTTPException(422, "ha_address_invalid") from None
    if (
        parts.scheme not in ("http", "https")
        or not (HOST.fullmatch(host) or ":" in host)
        or parts.username is not None
        or port == 0
    ):
        raise HTTPException(422, "ha_address_invalid")
    tls = parts.scheme == "https"
    return {"host": host, "port": port or (8123 if plain else 443 if tls else 80), "tls": tls}


def _merge(
    body: HomeAssistantInput, instance: DriverInstance | None, box: SecretBox
) -> tuple[dict[str, Any], dict[str, Any]]:
    settings = parse_url(body.url)
    token = "".join((body.token or "").split())  # copied with line breaks
    if token:
        return settings, {"token": token}
    if instance is None or instance.secrets is None:
        raise HTTPException(422, "ha_token_missing")
    if instance.config != settings:
        # Never hand a stored token to another server, or over an open connection.
        raise HTTPException(422, "ha_token_again")
    stored = full_config(instance, box)
    if "secret_error" in stored:
        raise HTTPException(422, stored["secret_error"])
    return settings, {"token": stored["token"]}


@router.get("")
def read_settings(db: DbDep) -> HomeAssistantStatus:
    return _status(find_driver(db, TYPE))


@router.put("")
async def save_settings(
    body: HomeAssistantInput, request: Request, db: DbDep, hub: HubDep, box: BoxDep
) -> HomeAssistantStatus:
    async with request.app.state.driver_lock:
        instance = find_driver(db, TYPE)
        settings, secrets = _merge(body, instance, box)
        if instance is None:
            instance = DriverInstance(type=TYPE, name="Home Assistant")
            db.add(instance)
        instance.config = settings
        instance.secrets = box.seal(secrets)
        instance.enabled = True
        db.commit()
        await hub.remove_driver(instance.id)
        await start_driver(db, hub, box, instance)
        return _status(instance)


@router.delete("")
async def disconnect(request: Request, db: DbDep, hub: HubDep) -> HomeAssistantStatus:
    """Stop the connection. Settings, datapoints and devices stay."""
    async with request.app.state.driver_lock:
        instance = find_driver(db, TYPE)
        if instance:
            instance.enabled = False
            db.commit()
            await hub.remove_driver(instance.id)
        return _status(instance)


@router.post("/test", status_code=204)
async def test_settings(body: HomeAssistantInput, db: DbDep, box: BoxDep) -> None:
    settings, secrets = _merge(body, find_driver(db, TYPE), box)
    db.close()
    await _ask({**settings, **secrets}, ())


async def _ask(config: dict[str, Any], questions: tuple[str, ...]) -> list[Any]:
    try:
        return await ask_once(config, questions)
    except DriverError as error:
        raise HTTPException(409, str(error)) from None


@router.post("/search")
async def search(request: Request, db: DbDep, box: BoxDep) -> list[FoundOut]:
    """What Home Assistant has right now. It stays in memory until it is taken over."""
    instance = find_driver(db, TYPE)
    if instance is None or not instance.enabled:
        raise HTTPException(409, "not_connected")
    config = full_config(instance, box)
    db.close()
    found = find_devices(*await _ask(config, QUESTIONS))
    request.app.state.home_assistant_found = {device.key: device for device in found}
    return found_out(found, db)


@router.post("/devices", status_code=201, dependencies=[Depends(announce_change)])
async def take_over(
    body: ChosenDevices, request: Request, db: DbDep, hub: HubDep
) -> list[DeviceOut]:
    found = getattr(request.app.state, "home_assistant_found", {})
    async with request.app.state.driver_lock:
        instance = find_driver(db, TYPE)
        if instance is None:
            raise HTTPException(409, "not_connected")
        return take_devices(body, found, instance, db, hub)
