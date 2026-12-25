"""Which datapoints a user may see and operate. The only place that decides this."""

from collections.abc import Sequence
from dataclasses import dataclass

from .models import Device, FloorPlan, Space, User
from .plans import Symbol, Visible, symbols_of


@dataclass(frozen=True)
class Access:
    everything: bool = False
    view: frozenset[int] = frozenset()
    operate: frozenset[int] = frozenset()

    def can_view(self, datapoint_id: int) -> bool:
        return self.everything or datapoint_id in self.view

    def can_operate(self, datapoint_id: int) -> bool:
        return self.everything or datapoint_id in self.operate


def access_for(user: User) -> Access:
    """Users get datapoints through granted views (milestone 6); until then, none."""
    return Access(everything=user.role == "admin")


def visible_home(
    user: User, spaces: Sequence[Space], devices: Sequence[Device]
) -> tuple[list[Space], list[Device]]:
    """What the user's home shows. Hiding a space hides everything in it."""
    if user.role != "admin":  # granted views come with milestone 6
        return [], []
    parents = {space.id: space.parent_id for space in spaces}
    hidden = {space.id for space in spaces if space.hidden}

    def is_hidden(space_id: int | None) -> bool:
        while space_id is not None:
            if space_id in hidden:
                return True
            space_id = parents.get(space_id)
        return False

    return (
        [space for space in spaces if not is_hidden(space.id)],
        [device for device in devices if not device.hidden and not is_hidden(device.space_id)],
    )


def can_see_plan(user: User, plan: FloorPlan) -> bool:
    return user.role == "admin"  # granted views come with milestone 6


def visible_plans(
    user: User,
    plans: Sequence[FloorPlan],
    spaces: Sequence[Space],
    devices: Sequence[Device],
) -> list[tuple[FloorPlan, list[Symbol]]]:
    """Published plans with the symbols that lead to something this user may see."""
    shown = [plan for plan in plans if plan.published is not None and can_see_plan(user, plan)]
    visible = Visible(
        devices={device.id for device in devices},
        plans={plan.id for plan in shown},
        spaces={space.id for space in spaces},
    )
    return [
        (plan, [symbol for symbol in symbols_of(plan.published) if visible.shows(symbol)])
        for plan in shown
    ]
