"""The diagrams of measuring devices."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .. import history, place
from ..access import access_for
from ..deps import DbDep, get_user
from ..history import Span
from ..models import Device, User, utcnow

router = APIRouter()


class MomentOut(BaseModel):
    at: datetime
    value: float | None
    low: float | None
    high: float | None


class CurveOut(BaseModel):
    day: date
    counted: bool
    unit: str | None
    start: datetime
    end: datetime
    step: int
    moments: list[MomentOut]
    since: datetime | None


@router.get("/devices/{device_id}/history")
def read_history(
    device_id: int,
    db: DbDep,
    user: Annotated[User, Depends(get_user)],
    span: Span = "day",
    day: Annotated[date | None, Query(ge=date(2000, 1, 1), le=date(2100, 1, 1))] = None,
) -> CurveOut:
    """The day, week or year around `day`, which is today without a choice."""
    device = db.get(Device, device_id)
    point = history.measured_point(device) if device else None
    # The same answer for all of them, so foreign ids cannot be probed.
    if device is None or point is None or not access_for(db, user, point.id).can_view(point.id):
        raise HTTPException(404, "not_found")
    zone = place.read(db).zone
    chosen = day or utcnow().astimezone(zone).date()
    found = history.curve(db, device, point, span, chosen, zone)
    return CurveOut.model_validate({"day": chosen, **vars(found)}, from_attributes=True)
