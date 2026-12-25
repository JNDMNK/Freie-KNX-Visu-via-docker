"""What a user may see and operate. The only place that decides this."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from .devices import KINDS, fixed_value
from .drivers.base import Value
from .models import Device, DeviceBinding, FloorPlan, Space, User, View, ViewPlan
from .plans import Symbol, Visible, symbols_of


@dataclass(frozen=True)
class Access:
    """Datapoints for the live connection."""

    everything: bool = False
    view: frozenset[int] = frozenset()
    operate: frozenset[int] = frozenset()
    # Datapoints that only scenes and push buttons use, with the values these may send.
    only: Mapping[int, frozenset[Value]] = field(default_factory=dict)

    def can_view(self, datapoint_id: int) -> bool:
        return self.everything or datapoint_id in self.view

    def can_operate(self, datapoint_id: int) -> bool:
        return self.everything or datapoint_id in self.operate

    def can_send(self, datapoint_id: int, value: Value) -> bool:
        return self.everything or datapoint_id not in self.only or value in self.only[datapoint_id]


@dataclass(frozen=True)
class House:
    """Everything there is, in the order of the admin."""

    spaces: Sequence[Space]
    devices: Sequence[Device]


@dataclass(frozen=True)
class Content:
    """What one view shows, or everything for an admin without a chosen view."""

    spaces: list[Space]
    devices: list[Device]
    plans: list[tuple[FloorPlan, list[Symbol]]]


def load_house(db: DbSession, datapoint_id: int | None = None) -> House:
    """With a datapoint: only the devices that use it."""
    devices = (
        select(Device)
        .options(selectinload(Device.bindings).joinedload(DeviceBinding.datapoint))
        .order_by(Device.position, Device.id)
    )
    if datapoint_id is not None:
        devices = devices.where(Device.bindings.any(DeviceBinding.datapoint_id == datapoint_id))
    return House(
        db.scalars(select(Space).order_by(Space.position, Space.id)).all(),
        db.scalars(devices).all(),
    )


def _inside(spaces: Sequence[Space], tops: set[int]) -> set[int]:
    """These spaces and everything in them."""
    parents = {space.id: space.parent_id for space in spaces}

    def belongs(space_id: int | None) -> bool:
        while space_id is not None:
            if space_id in tops:
                return True
            space_id = parents.get(space_id)
        return False

    return {space.id for space in spaces if belongs(space.id)}


def shown_devices(house: House, view: View | None) -> list[Device]:
    """Hiding a space hides everything in it, for everyone."""
    hidden = _inside(house.spaces, {space.id for space in house.spaces if space.hidden})
    visible = [
        device
        for device in house.devices
        if not device.hidden and (device.space_id is None or device.space_id not in hidden)
    ]
    if view is None:
        return visible
    granted = _inside(house.spaces, {space.id for space in view.spaces})
    exceptions = {item.device_id: item.shown for item in view.devices}
    return [device for device in visible if exceptions.get(device.id, device.space_id in granted)]


def content_of(db: DbSession, house: House, view: View | None) -> Content:
    devices = shown_devices(house, view)
    hidden = _inside(house.spaces, {space.id for space in house.spaces if space.hidden})
    if view is None:
        wanted = {space.id for space in house.spaces}
    else:
        wanted = _inside(house.spaces, {space.id for space in view.spaces})
        wanted |= {device.space_id for device in devices if device.space_id is not None}
        parents = {space.id: space.parent_id for space in house.spaces}
        for space_id in list(wanted):  # the building and floor above give a room its place
            above = parents.get(space_id)
            while above is not None:
                wanted.add(above)
                above = parents.get(above)
    spaces = [space for space in house.spaces if space.id in wanted - hidden]

    query = select(FloorPlan).where(FloorPlan.published.is_not(None))
    if view is not None:
        query = query.join(ViewPlan).where(ViewPlan.view_id == view.id)
    plans = [
        plan
        for plan in db.scalars(query.order_by(FloorPlan.position, FloorPlan.id))
        if plan.published is not None
    ]
    visible = Visible(
        devices={device.id for device in devices},
        plans={plan.id for plan in plans},
        spaces={space.id for space in spaces},
    )
    return Content(
        spaces,
        devices,
        [
            (plan, [symbol for symbol in symbols_of(plan.published) if visible.shows(symbol)])
            for plan in plans
        ],
    )


def views_of(db: DbSession, user: User) -> list[tuple[View, bool]]:
    """The views of this user, and whether they may operate the devices in them."""
    if user.role == "admin":
        views = db.scalars(select(View).order_by(View.position, View.id))
        return [(view, True) for view in views]
    grants = sorted(user.grants, key=lambda grant: (grant.view.position, grant.view_id))
    return [(grant.view, grant.operate) for grant in grants]


def usable_slots(device: Device, operate: bool) -> dict[str, int]:
    """Someone who may only look gets the status of a device and not where commands go."""
    slots = KINDS[device.kind].slots
    return {
        binding.slot: binding.datapoint_id
        for binding in device.bindings
        if operate or not slots[binding.slot].command
    }


def access_for(db: DbSession, user: User, datapoint_id: int | None = None) -> Access:
    """All views of a user together. With a datapoint the answer is quick, but only right for it."""
    if user.role == "admin":
        return Access(everything=True)
    return access_to(db, views_of(db, user), datapoint_id)


def access_to(
    db: DbSession, views: Sequence[tuple[View, bool]], datapoint_id: int | None = None
) -> Access:
    if not views:
        return Access()
    house = load_house(db, datapoint_id)
    view: set[int] = set()
    operate: set[int] = set()
    fixed: dict[int, set[Value]] = {}
    free: set[int] = set()
    for item, may_operate in views:
        for device in shown_devices(house, item):
            view.update(usable_slots(device, operate=False).values())
            for binding in device.bindings if may_operate else ():
                if not KINDS[device.kind].slots[binding.slot].command:
                    continue
                operate.add(binding.datapoint_id)
                value = fixed_value(device, binding.slot, binding.datapoint.value_type)
                if value is None:
                    free.add(binding.datapoint_id)
                else:
                    fixed.setdefault(binding.datapoint_id, set()).add(value)
    only = {key: frozenset(values) for key, values in fixed.items() if key not in free}
    return Access(view=frozenset(view), operate=frozenset(operate), only=only)


def can_see_plan(db: DbSession, user: User, plan: FloorPlan) -> bool:
    if user.role == "admin":
        return True
    return plan.published is not None and any(
        db.get(ViewPlan, (view.id, plan.id)) for view, _ in views_of(db, user)
    )
