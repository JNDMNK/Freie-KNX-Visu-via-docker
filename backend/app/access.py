"""Which datapoints a user may see and operate. The only place that decides this."""

from dataclasses import dataclass

from .models import User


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
