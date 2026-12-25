"""How far the setup is, for the assistant that leads an admin through it."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from .. import remote_access
from ..deps import DbDep, get_admin
from ..models import Datapoint, Device, DriverInstance, FloorPlan, Setting, User, View

KEY = "setup_guide"
router = APIRouter(prefix="/admin/guide", dependencies=[Depends(get_admin)])


class Guide(BaseModel):
    """`active` until the admin ends the assistant. The rest: which steps are done."""

    active: bool
    connection: bool
    datapoints: bool
    devices: bool
    plans: bool
    users: bool
    access: bool


def begin(db: DbSession) -> None:
    """With the first account. An installation from before the assistant never shows it."""
    db.merge(Setting(key=KEY, value={"active": True}))


@router.get("")
def read_guide(db: DbDep) -> Guide:
    setting = db.get(Setting, KEY)

    def some(column: object, *conditions: object, more_than: int = 0) -> bool:
        query = select(func.count()).select_from(column).where(*conditions)  # type: ignore[arg-type]
        return (db.scalar(query) or 0) > more_than

    return Guide(
        active=bool(setting and setting.value.get("active")),
        connection=some(DriverInstance, DriverInstance.enabled),
        datapoints=some(Datapoint),
        devices=some(Device),
        plans=some(FloorPlan, FloorPlan.published.is_not(None)),
        users=some(View) and some(User, more_than=1),
        access=remote_access.read(db).domain is not None,
    )


@router.delete("", status_code=204)
def end_guide(db: DbDep) -> None:
    db.merge(Setting(key=KEY, value={"active": False}))
    db.commit()
