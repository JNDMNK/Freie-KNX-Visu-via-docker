"""Managing schedules, and the time zone and position of the house. Admins only."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session as DbSession

from .. import place, schedules
from ..deps import DbDep, HubDep, get_admin
from ..devices import KINDS, fixed_value
from ..drivers.base import ValueType, check_value
from ..models import Device, Schedule, ScheduleAction, utcnow
from ..place import Place
from ..sun import sun_event

router = APIRouter(prefix="/admin", dependencies=[Depends(get_admin)])

type Minute = Annotated[int, Field(ge=0, lt=schedules.DAY)]


def _check_days(days: list[int]) -> list[int]:
    if not days or any(day not in range(7) for day in days):
        raise ValueError("not days of a week")
    return sorted(set(days))


class ActionIn(BaseModel):
    device_id: int
    slot: str = Field(max_length=32)
    value: Any


class ScheduleIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    enabled: bool = True
    days: Annotated[list[int], AfterValidator(_check_days)]  # 0 = Monday
    start: Literal["time", "sunrise", "sunset"]
    minute: Minute = 0  # of the day, for `time`
    offset: int = Field(default=0, ge=-180, le=180)  # minutes, for the sun
    earliest: Minute | None = None
    latest: Minute | None = None
    actions: list[ActionIn] = Field(min_length=1, max_length=200)


class ScheduleOut(ScheduleIn):
    id: int
    actions: list[ActionIn]  # none are left when all devices are gone
    next_run: datetime | None
    last_run_at: datetime | None
    last_error: str | None


class PlaceOut(BaseModel):
    timezone: str
    latitude: float | None
    longitude: float | None
    # Of today, so an admin sees at once whether the position is right.
    sunrise: datetime | None
    sunset: datetime | None


class ScheduleSetup(BaseModel):
    place: PlaceOut
    schedules: list[ScheduleOut]


class RunOut(BaseModel):
    error: str | None


class Enabled(BaseModel):
    enabled: bool


def _place_out(where: Place) -> PlaceOut:
    today = utcnow().astimezone(where.zone).date()

    def event(rising: bool) -> datetime | None:
        if where.latitude is None or where.longitude is None:
            return None
        return sun_event(today, where.latitude, where.longitude, rising)

    return PlaceOut(**where.model_dump(), sunrise=event(True), sunset=event(False))


def _out(schedule: Schedule, where: Place) -> ScheduleOut:
    fields = {
        name: getattr(schedule, name)
        for name in ("id", "last_run_at", "last_error", *ScheduleIn.model_fields)
        if name != "actions"
    }
    return ScheduleOut(
        **fields,
        actions=[
            ActionIn.model_validate(action, from_attributes=True) for action in schedule.actions
        ],
        next_run=schedules.next_run(schedule, utcnow(), where),
    )


def _get(db: DbSession, schedule_id: int) -> Schedule:
    schedule = db.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(404, "not_found")
    return schedule


def _action(db: DbSession, body: ActionIn, position: int) -> ScheduleAction:
    device = db.get(Device, body.device_id)
    bindings = {item.slot: item for item in device.bindings} if device else {}
    binding = bindings.get(body.slot)
    if device is None or binding is None or not KINDS[device.kind].slots[body.slot].command:
        raise HTTPException(422, "schedule_invalid")
    value = fixed_value(device, body.slot, binding.datapoint.value_type)
    if value is None:
        try:
            value = check_value(ValueType(binding.datapoint.value_type), body.value)
        except ValueError:
            raise HTTPException(422, "schedule_invalid") from None
    return ScheduleAction(device_id=device.id, slot=body.slot, value=value, position=position)


def _fill(db: DbSession, schedule: Schedule, body: ScheduleIn) -> None:
    if body.start != "time" and place.read(db).latitude is None:
        raise HTTPException(422, "place_missing")
    if body.earliest is not None and body.latest is not None and body.earliest > body.latest:
        raise HTTPException(422, "schedule_invalid")
    actions = [_action(db, item, position) for position, item in enumerate(body.actions)]
    for name in ScheduleIn.model_fields:
        if name != "actions":
            setattr(schedule, name, getattr(body, name))
    if body.start == "time":
        schedule.offset, schedule.earliest, schedule.latest = 0, None, None
    else:
        schedule.minute = 0
    schedule.actions = actions


@router.get("/schedules")
def read_schedules(db: DbDep) -> ScheduleSetup:
    where = place.read(db)
    return ScheduleSetup(
        place=_place_out(where),
        schedules=[_out(schedule, where) for schedule in schedules.load_schedules(db)],
    )


@router.post("/schedules", status_code=201)
def add_schedule(body: ScheduleIn, db: DbDep) -> ScheduleOut:
    schedule = Schedule()
    _fill(db, schedule, body)
    db.add(schedule)
    db.commit()
    return _out(schedule, place.read(db))


@router.put("/schedules/{schedule_id}")
def change_schedule(schedule_id: int, body: ScheduleIn, db: DbDep) -> ScheduleOut:
    schedule = _get(db, schedule_id)
    _fill(db, schedule, body)
    db.commit()
    return _out(schedule, place.read(db))


@router.put("/schedules/{schedule_id}/enabled", status_code=204)
def enable_schedule(schedule_id: int, body: Enabled, db: DbDep) -> None:
    """On its own, so a schedule with a changed device can still be switched off."""
    _get(db, schedule_id).enabled = body.enabled
    db.commit()


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: int, db: DbDep) -> None:
    db.delete(_get(db, schedule_id))
    db.commit()


@router.post("/schedules/{schedule_id}/run")
async def run_schedule(schedule_id: int, db: DbDep, hub: HubDep) -> RunOut:
    """Now, to try it out."""
    _get(db, schedule_id)
    return RunOut(error=await schedules.run(db.get_bind().engine, hub, schedule_id))


@router.put("/place")
def change_place(body: Place, db: DbDep) -> PlaceOut:
    place.save(db, body)
    return _place_out(body)
