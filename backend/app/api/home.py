"""The house as the signed-in user may see it. Live values come over the WebSocket."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from ..access import visible_home, visible_plans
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
    slots: dict[str, int]


class PlanOut(BaseModel):
    id: int
    name: str
    space_id: int | None
    width: int
    height: int
    image: str
    symbols: list[Symbol]


class Home(BaseModel):
    spaces: list[SpaceOut]
    devices: list[DeviceOut]
    plans: list[PlanOut]


def space_out(space: Space) -> SpaceOut:
    return SpaceOut.model_validate(space, from_attributes=True)


def device_out(device: Device) -> DeviceOut:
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
        slots={binding.slot: binding.datapoint_id for binding in device.bindings},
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
def read_home(db: DbDep, user: Annotated[User, Depends(get_user)]) -> Home:
    spaces = db.scalars(select(Space).order_by(Space.position, Space.id)).all()
    devices = db.scalars(select(Device).order_by(Device.position, Device.id)).all()
    shown_spaces, shown_devices = visible_home(user, spaces, devices)
    plans = db.scalars(select(FloorPlan).order_by(FloorPlan.position, FloorPlan.id)).all()
    return Home(
        spaces=[space_out(space) for space in shown_spaces],
        devices=[device_out(device) for device in shown_devices],
        plans=[
            plan_out(plan, symbols)
            for plan, symbols in visible_plans(user, plans, shown_spaces, shown_devices)
        ],
    )
