"""Reading the log of commands. Admins only."""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select

from ..deps import DbDep, get_admin
from ..models import Activity

router = APIRouter(prefix="/admin/activity", dependencies=[Depends(get_admin)])

PAGE = 100


class ActivityOut(BaseModel):
    id: int
    at: datetime
    who: str
    is_panel: bool
    device: str
    room: str | None
    slot: str | None
    value_type: str
    unit: str | None
    value: Any
    error: str | None


class ActivityPage(BaseModel):
    entries: list[ActivityOut]
    more: bool


@router.get("")
def read_activity(
    db: DbDep, before: int | None = None, search: Annotated[str, Query(max_length=100)] = ""
) -> ActivityPage:
    """The newest first."""
    query = select(Activity).order_by(Activity.id.desc()).limit(PAGE + 1)
    if before is not None:
        query = query.where(Activity.id < before)
    for word in search.split():
        query = query.where(
            Activity.who.icontains(word, autoescape=True)
            | Activity.device.icontains(word, autoescape=True)
            | Activity.room.icontains(word, autoescape=True)
        )
    found = db.scalars(query).all()
    return ActivityPage(
        entries=[ActivityOut.model_validate(entry, from_attributes=True) for entry in found[:PAGE]],
        more=len(found) > PAGE,
    )
