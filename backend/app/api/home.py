"""The house as the signed-in user may see it. Live values come over the WebSocket."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from ..access import content_of, load_house, usable_slots, views_of
from ..deps import DbDep, get_user
from ..devices import KINDS
from ..models import Device, FloorPlan, Space, User
from ..plans import Symbol

router = APIRouter()


class SpaceOut(BaseModel):
    id: int
    parent_id: int | None
    kind: str
    name: str
    hidden: bool


class DeviceOut(BaseModel):
    id: int
    kind: str
    category: str
    name: str
    space_id: int | None
    favorite: bool
    hidden: bool
    confirm: bool
    inverted: bool
    number: int | None
    slots: dict[str, int]


class PlanOut(BaseModel):
    id: int
    name: str
    space_id: int | None
    width: int
    height: int
    image: str
    symbols: list[Symbol]


class ScreenSettings(BaseModel):
    """How a view looks on one class of devices."""

    model_config = ConfigDict(extra="forbid")

    # The page to begin with, as in the address of the app. None: as set for the whole view.
    start: str | None = Field(
        default=None, pattern=r"^(raeume|karte|szenen|raum/[0-9]{1,9}|karte/[0-9]{1,9})$"
    )
    tiles: Literal["small", "medium", "large"] = "medium"
    hidden: list[Literal["overview", "favorites", "scenes", "rooms"]] = Field(
        default=[], max_length=4
    )


class ViewSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["both", "rooms", "map"] = "both"
    start: Literal["raeume", "karte"] = "raeume"
    pc: ScreenSettings = ScreenSettings()
    tablet: ScreenSettings = ScreenSettings()
    phone: ScreenSettings = ScreenSettings()
    panel: ScreenSettings = ScreenSettings()


class ViewName(BaseModel):
    id: int
    name: str


class Home(BaseModel):
    view: int | None
    views: list[ViewName]
    settings: ViewSettings
    spaces: list[SpaceOut] = []
    devices: list[DeviceOut] = []
    plans: list[PlanOut] = []


def space_out(space: Space) -> SpaceOut:
    return SpaceOut.model_validate(space, from_attributes=True)


def device_out(device: Device, operate: bool = True) -> DeviceOut:
    return DeviceOut(
        id=device.id,
        kind=device.kind,
        category=KINDS[device.kind].category,
        name=device.name,
        space_id=device.space_id,
        favorite=device.favorite,
        hidden=device.hidden,
        confirm=device.confirm,
        inverted=device.inverted,
        number=device.number,
        slots=usable_slots(device, operate),
    )


def plan_out(plan: FloorPlan, symbols: list[Symbol]) -> PlanOut:
    return PlanOut(
        id=plan.id,
        name=plan.name,
        space_id=plan.space_id,
        width=plan.width,
        height=plan.height,
        image=f"/api/plans/{plan.id}/image?v={plan.image_hash}",
        symbols=symbols,
    )


@router.get("/home")
async def read_home(
    db: DbDep, user: Annotated[User, Depends(get_user)], view: int | None = None
) -> Home:
    """One view. Without a choice, or if it is gone: everything for admins, else the first one."""
    # Async although it only reads the database: all browsers load this at once after a change, and
    # in threads they slow each other down so much that it takes several times as long.
    views = views_of(db, user)
    chosen, operate = next((item for item in views if item[0].id == view), (None, True))
    if chosen is None and user.role != "admin":
        if not views:
            return Home(view=None, views=[], settings=ViewSettings())
        chosen, operate = views[0]
    content = content_of(db, load_house(db), chosen)
    return Home(
        view=chosen.id if chosen else None,
        views=[ViewName(id=item.id, name=item.name) for item, _ in views],
        settings=ViewSettings.model_validate(chosen.settings if chosen else {}),
        spaces=[space_out(space) for space in content.spaces],
        devices=[device_out(device, operate) for device in content.devices],
        plans=[plan_out(plan, symbols) for plan, symbols in content.plans],
    )
