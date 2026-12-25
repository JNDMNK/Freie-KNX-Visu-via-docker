"""The pages of a wall panel, its live status and its commands.

The key is part of the address of a page, as a panel cannot type anything. It is sent in a header
or in the first WebSocket message everywhere else, because uvicorn logs the paths of WebSockets.
"""

import asyncio
import io
import json
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.templating import Jinja2Templates
from PIL import Image
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .. import activity
from ..access import Access, access_to, content_of, load_house, usable_slots
from ..api.home import ViewSettings
from ..deps import DbDep, HubDep, require_local
from ..devices import KINDS
from ..drivers.base import ValueType
from ..live import LiveHub, WriteRefused
from ..models import Device, FloorPlan, Panel, View, utcnow
from ..network import identify_client, is_same_origin
from ..security import hash_token
from .status import CONTAINERS, MODES, cells, rooms_of, status_of, summary

PANEL_DIR = Path(__file__).parent
ICONS: dict[str, str] = json.loads((PANEL_DIR / "icons.json").read_text())
# Fits a panel of the first and second generation, and both when zoomed in.
PLAN_WIDTHS = (480, 800, 1600)
SEEN_EVERY = timedelta(minutes=1)
HEARTBEAT_SECONDS = 15.0
KEY_SECONDS = 10.0
COLLECT_SECONDS = 0.1  # several changes at once become one message
UNKNOWN_KEY = 4401
POLICY = 1008

CATEGORIES = {
    "light": "Licht",
    "shading": "Beschattung",
    "climate": "Klima",
    "security": "Sicherheit",
    "scene": "Szenen und Taster",
    "other": "Sonstiges",
}
LISTS = {
    "alarms": "Alarme",
    "lights": "Lichter an",
    "windows": "Offene Fenster",
    "temperatures": "Temperaturen",
    "uncertain": "Ohne sicheren Status",
}
LEVEL_NAMES = {
    "brightness": "Helligkeit",
    "position": "Position",
    "slat": "Lamelle",
    "color_temperature": "Farbtemperatur",
}

# The same choice as `frontend/src/color.ts`.
COLORS = {
    "Warmweiß": "#ffb46b",
    "Weiß": "#ffffff",
    "Rot": "#ff0000",
    "Orange": "#ff7800",
    "Gelb": "#ffd200",
    "Grün": "#00ff00",
    "Türkis": "#00ffc8",
    "Blau": "#0000ff",
    "Violett": "#8c00ff",
    "Pink": "#ff0096",
}

router = APIRouter()
templates = Jinja2Templates(directory=PANEL_DIR / "templates")


class Home:
    """What one panel shows, read from the database once."""

    def __init__(self, db: DbSession, view: View, operate: bool, name: str = "") -> None:
        self.name = name  # of the panel
        self.settings = ViewSettings.model_validate(view.settings)
        self.access: Access = access_to(db, [(view, operate)])
        content = content_of(db, load_house(db), view)
        self.devices = {device.id: device for device in content.devices}
        self.scenes = [item for item in content.devices if KINDS[item.kind].category == "scene"]
        self.usable = {device.id: usable_slots(device, operate) for device in content.devices}
        has_rooms = self.settings.mode != "map"
        self.spaces = {space.id: space for space in content.spaces if has_rooms}
        self.rooms = rooms_of(content.spaces, content.devices) if has_rooms else []
        self.plans = content.plans if self.settings.mode != "rooms" else []

    def cells(self, hub: LiveHub) -> dict[str, dict[str, Any]]:
        return cells(self.rooms, list(self.devices.values()), self.usable, hub.look)

    def state(self, hub: LiveHub) -> dict[str, Any]:
        down = any(driver["state"] != "connected" for driver in hub.driver_list(self.access))
        return {"revision": hub.revision, "interrupted": down, "cells": self.cells(hub)}

    def start(self) -> list[str]:
        """As `startPage` in the browser app. A shared panel does not remember a last choice."""
        for page in (self.settings.panel.start, self.settings.start):
            name, _, target = (page or "").partition("/")
            if name == "karte" and any(target in ("", str(plan.id)) for plan, _ in self.plans):
                return [name, target]
            if name == "szenen" and self.scenes:
                return [name, ""]
            if name == "raeume" and self.settings.mode != "map":
                return [name, ""]
            if name == "raum" and target in {str(space_id) for space_id in self.spaces}:
                return [name, target]
        return ["karte" if self.settings.mode == "map" else "raeume", ""]


def find_panel(db: DbSession, key: str) -> Panel | None:
    panel = db.scalar(select(Panel).where(Panel.key_hash == hash_token(key)))
    if panel and (panel.last_seen_at is None or utcnow() - panel.last_seen_at > SEEN_EVERY):
        panel.last_seen_at = utcnow()
        db.commit()
    return panel


def _load(db: DbSession, key: str) -> Home | None:
    panel = find_panel(db, key)
    return Home(db, panel.view, panel.operate, panel.name) if panel else None


def render(
    request: Request,
    home: Home,
    hub: LiveHub,
    base: str,
    page: str = "",
    target: str = "",
    key: str = "",
) -> Response:
    """One page. Without a key it stays as it is, for the preview."""
    is_start = not page
    if is_start:
        page, target = home.start()
    context: dict[str, Any] = {
        "base": base,
        "key": key,
        "home": home,
        "page": page,
        "is_start": is_start,
        "state": home.state(hub),
        "version": request.app.state.settings.version,
        "icons": ICONS,
        "containers": CONTAINERS,
        "widths": PLAN_WIDTHS,
        "status_of": lambda device: status_of(device, hub.look),
    }
    found = _page(home, hub, page, target)
    if found is None:
        context |= {"page": "meldung", "text": "Das gibt es hier nicht mehr."}
    else:
        context |= found
    return templates.TemplateResponse(
        request, "panel.html", context, headers={"Cache-Control": "no-store"}
    )


def _page(home: Home, hub: LiveHub, page: str, target: str) -> dict[str, Any] | None:
    number = int(target) if target.isdecimal() and len(target) < 10 else None
    if page == "raeume" and home.settings.mode != "map":
        return {
            "favorites": [device for device in home.devices.values() if device.favorite],
            "scenes": home.scenes,
            "lists": LISTS,
            "place": number,
        }
    if page == "raum":
        room = next((room for room in home.rooms if room.id == number), None)
        if room is None:
            return None
        groups = [
            (title, [item for item in room.devices if KINDS[item.kind].category == category])
            for category, title in CATEGORIES.items()
        ]
        return {"room": room, "groups": [group for group in groups if group[1]]}
    if page == "karte" and home.plans:
        plans = {plan.id: (plan, symbols) for plan, symbols in home.plans}
        plan, symbols = plans.get(number or 0, home.plans[0])
        return {"plan": plan, "symbols": symbols}
    if page == "szenen" and home.scenes:
        return {"scenes": home.scenes}
    if page == "geraet" and number in home.devices:
        device = home.devices[number]
        usable = home.usable[device.id]
        color = hub.look(usable["color"]) if "color" in usable else None
        has_white = color and color[0].value_type is ValueType.COLOR_WHITE
        colors = {
            name: ("#000000ff" if name == "Weiß" else f"{value}00") if has_white else value
            for name, value in COLORS.items()
        }
        return {
            "device": device,
            "levels": _levels(home, device),
            "colors": colors,
            "modes": MODES,
        }
    if page == "liste" and target in LISTS:
        shown = [(device, status_of(device, hub.look)) for device in home.devices.values()]
        devices = summary(shown, hub.look).get(target, ("", []))[1]
        return {"title": LISTS[target], "devices": devices}
    return None


def _levels(home: Home, device: Device) -> dict[str, str]:
    return {slot: text for slot, text in LEVEL_NAMES.items() if slot in home.usable[device.id]}


@router.get("/p/{key}", dependencies=[Depends(require_local)])
@router.get("/p/{key}/{page}", dependencies=[Depends(require_local)])
@router.get("/p/{key}/{page}/{target}", dependencies=[Depends(require_local)])
async def read_page(
    key: str, request: Request, db: DbDep, hub: HubDep, page: str = "", target: str = ""
) -> Response:
    home = _load(db, key)
    if home is None:
        return templates.TemplateResponse(
            request, "closed.html", status_code=404, headers={"Cache-Control": "no-store"}
        )
    return render(request, home, hub, f"/panel/p/{key}", page, target, key)


@router.get("/plan/{plan_id}", dependencies=[Depends(require_local)])
def read_plan(plan_id: int, key: str, w: int, db: DbDep) -> Response:
    home = _load(db, key)
    plan = home and next((plan for plan, _ in home.plans if plan.id == plan_id), None)
    if not plan:
        raise HTTPException(404, "not_found")
    return scaled_plan(plan, w)


def scaled_plan(plan: FloorPlan, width: int) -> Response:
    if width not in PLAN_WIDTHS:
        raise HTTPException(404, "not_found")
    # The address contains the hash of the picture, so it never changes.
    headers = {"Cache-Control": "private, max-age=86400"}
    content = _scale(_Picture(plan.image_hash, plan.image), width)
    return Response(content, media_type="image/png", headers=headers)


class _Picture:
    """The hash decides whether two are the same, so the cache does not compare megabytes."""

    def __init__(self, key: str, content: bytes) -> None:
        self.key, self.content = key, content

    def __hash__(self) -> int:
        return hash(self.key)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Picture) and other.key == self.key


@lru_cache(maxsize=12)
def _scale(picture: _Picture, width: int) -> bytes:
    with Image.open(io.BytesIO(picture.content), formats=("PNG", "JPEG")) as image:
        scaled = image.convert("RGBA")
        scaled.thumbnail((width, width * 4))
        # Old browsers and dark plans: always on white, as in the app.
        page = Image.new("RGB", scaled.size, "white")
        page.paste(scaled, mask=scaled)
    out = io.BytesIO()
    page.save(out, "PNG", optimize=True)
    return out.getvalue()


PanelKey = Annotated[str, Header(alias="X-Panel-Key", max_length=100)]


@router.get("/state", dependencies=[Depends(require_local)])
async def read_state(key: PanelKey, db: DbDep, hub: HubDep) -> dict[str, Any]:
    """For browsers without a working WebSocket."""
    home = _load(db, key)
    if home is None:
        raise HTTPException(404, "not_found")
    return home.state(hub)


class Command(BaseModel):
    device: int
    slot: str
    value: bool | int | float | str


@router.post("/command", dependencies=[Depends(require_local)])
async def send_command(
    body: Command, key: PanelKey, db: DbDep, hub: HubDep
) -> dict[str, str | None]:
    home = _load(db, key)
    if home is None:
        raise HTTPException(404, "not_found")
    datapoint = home.usable.get(body.device, {}).get(body.slot)
    error = None
    try:
        if datapoint is None:
            raise WriteRefused("not_allowed")
        await hub.write(home.access, datapoint, body.value)
    except WriteRefused as refused:
        error = str(refused)
    if datapoint is not None:
        activity.record(
            db.get_bind().engine, hub, home.name, datapoint, body.value, error, source="panel"
        )
    return {"error": error}


@router.websocket("/ws")
async def live(socket: WebSocket) -> None:
    client = identify_client(socket, socket.app.state.settings)
    if not client.is_local or not is_same_origin(socket):
        await socket.close(POLICY)
        return
    await socket.accept()
    try:
        async with asyncio.timeout(KEY_SECONDS):
            key = await socket.receive_text()
    except TimeoutError:
        await socket.close(POLICY)
        return
    except WebSocketDisconnect:
        return
    push = asyncio.create_task(_push(socket, key))
    leave = asyncio.create_task(_until_gone(socket))
    try:
        await asyncio.wait([push, leave], return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (push, leave):
            task.cancel()
        await asyncio.wait([push, leave])
    error = None if push.cancelled() else push.exception()
    if error and not isinstance(error, WebSocketDisconnect):
        raise error


async def _until_gone(socket: WebSocket) -> None:
    """Commands come by request, so there is nothing to read here."""
    while (await socket.receive())["type"] != "websocket.disconnect":
        pass


async def _push(socket: WebSocket, key: str) -> None:
    hub: LiveHub = socket.app.state.live

    def load() -> Home | None:
        with DbSession(socket.app.state.engine) as db:
            return _load(db, key)

    subscription = hub.subscribe(Access(), "")
    try:
        home = load()
        sent: dict[str, Any] = {}
        while home is not None:
            subscription.set_access(home.access)
            subscription.wake.clear()
            subscription.changed.clear()
            subscription.recheck = False
            state = home.state(hub)
            now = state["cells"]
            state["cells"] = {name: cell for name, cell in now.items() if sent.get(name) != cell}
            sent = now
            await socket.send_json(state)
            await asyncio.sleep(COLLECT_SECONDS)
            try:
                async with asyncio.timeout(HEARTBEAT_SECONDS):
                    await subscription.wake.wait()
            except TimeoutError:
                subscription.recheck = True  # the panel may have been removed
            if subscription.recheck:
                home = load()
        await socket.close(UNKNOWN_KEY)
    finally:
        hub.unsubscribe(subscription)
