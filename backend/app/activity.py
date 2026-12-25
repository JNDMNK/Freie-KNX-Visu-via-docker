"""The log of commands: who switched what, and when. Values from the bus are not in it."""

import logging
from datetime import timedelta

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DbSession

from .devices import KINDS, fixed_value
from .drivers.base import Value, check_value
from .live import LiveHub
from .models import Activity, Device, DeviceBinding, Space, utcnow

log = logging.getLogger(__name__)

KEEP = timedelta(days=90)
KEEP_ENTRIES = 20_000


def _device_of(db: DbSession, point_id: int, value: Value | None) -> tuple[Device, str] | None:
    """Several scenes share an address, so the value tells which one it was."""
    bindings = db.scalars(
        select(DeviceBinding).join(Device).where(DeviceBinding.datapoint_id == point_id)
    )
    found = None
    for binding in bindings:
        device, slot = binding.device, binding.slot
        if not KINDS[device.kind].slots[slot].command:
            continue
        fixed = fixed_value(device, slot, binding.datapoint.value_type)
        if fixed is None or fixed == value:
            return device, slot
        found = found or (device, slot)
    return found


def record(
    engine: Engine,
    hub: LiveHub,
    who: str,
    point_id: int,
    value: object,
    error: str | None,
    is_panel: bool = False,
) -> None:
    """The command is over by now, so a problem here must not look like a failed command."""
    seen = hub.look(point_id)
    if seen is None:
        return
    spec = seen[0]
    checked: Value | None
    try:
        checked = check_value(spec.value_type, value)
    except ValueError:
        checked = None
    try:
        with DbSession(engine) as db:
            found = _device_of(db, point_id, checked)
            space = db.get(Space, found[0].space_id) if found and found[0].space_id else None
            db.add(
                Activity(
                    who=who,
                    is_panel=is_panel,
                    device=found[0].name if found else spec.name,
                    room=space.name if space else None,
                    slot=found[1] if found else None,
                    value_type=spec.value_type,
                    unit=spec.unit,
                    value=checked,
                    error=error,
                )
            )
            newest = db.scalar(select(func.max(Activity.id))) or 0
            old = (Activity.at < utcnow() - KEEP) | (Activity.id <= newest - KEEP_ENTRIES)
            db.execute(delete(Activity).where(old))
            db.commit()
    except SQLAlchemyError:
        log.exception("A command could not be written to the log")
