"""Managing views. Who sees them is set with the users."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..deps import DbDep, announce_change, get_admin
from ..models import Device, FloorPlan, Space, View, ViewDevice
from .home import ViewSettings
from .rooms import Name, Order, reorder

router = APIRouter(
    prefix="/admin/views", dependencies=[Depends(get_admin), Depends(announce_change)]
)

type Ids = list[int]


class ViewIn(BaseModel):
    name: Name
    settings: ViewSettings = ViewSettings()
    spaces: Ids = Field(default=[], max_length=5000)
    plans: Ids = Field(default=[], max_length=1000)
    # Exceptions from the rooms above.
    devices_shown: Ids = Field(default=[], max_length=5000)
    devices_left_out: Ids = Field(default=[], max_length=5000)


class ViewOut(ViewIn):
    id: int


def _out(view: View) -> ViewOut:
    return ViewOut(
        id=view.id,
        name=view.name,
        settings=ViewSettings.model_validate(view.settings),
        spaces=sorted(space.id for space in view.spaces),
        plans=sorted(plan.id for plan in view.plans),
        devices_shown=sorted(item.device_id for item in view.devices if item.shown),
        devices_left_out=sorted(item.device_id for item in view.devices if not item.shown),
    )


def _get(db: DbDep, view_id: int) -> View:
    view = db.get(View, view_id)
    if view is None:
        raise HTTPException(404, "not_found")
    return view


def _fill(db: DbDep, view: View, body: ViewIn) -> None:
    view.name, view.settings = body.name, body.settings.model_dump()
    # Something deleted in another browser meanwhile is simply gone here as well.
    view.spaces = list(db.scalars(select(Space).where(Space.id.in_(body.spaces))))
    view.plans = list(db.scalars(select(FloorPlan).where(FloorPlan.id.in_(body.plans))))
    wanted = dict.fromkeys(body.devices_left_out, False) | dict.fromkeys(body.devices_shown, True)
    known = set(db.scalars(select(Device.id).where(Device.id.in_(wanted))))
    old = {item.device_id: item for item in view.devices}
    exceptions = []
    for device_id in known:
        item = old.get(device_id) or ViewDevice(device_id=device_id)
        item.shown = wanted[device_id]
        exceptions.append(item)
    view.devices = exceptions


@router.get("")
def read_views(db: DbDep) -> list[ViewOut]:
    return [_out(view) for view in db.scalars(select(View).order_by(View.position, View.id))]


@router.post("", status_code=201)
def add_view(body: ViewIn, db: DbDep) -> ViewOut:
    view = View(position=(db.scalar(select(func.max(View.position))) or 0) + 1)
    _fill(db, view, body)
    db.add(view)
    db.commit()
    return _out(view)


@router.put("/order", status_code=204)
def order_views(body: Order, db: DbDep) -> None:
    reorder(db.scalars(select(View).order_by(View.position, View.id)).all(), body.ids)
    db.commit()


@router.put("/{view_id}")
def change_view(view_id: int, body: ViewIn, db: DbDep) -> ViewOut:
    view = _get(db, view_id)
    _fill(db, view, body)
    db.commit()
    return _out(view)


@router.delete("/{view_id}", status_code=204)
def delete_view(view_id: int, db: DbDep) -> None:
    db.delete(_get(db, view_id))
    db.commit()
