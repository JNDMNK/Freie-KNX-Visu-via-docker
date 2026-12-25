"""Where the house stands: its time zone for all clocks, and its position for the sun."""

import os
from functools import cache
from typing import Annotated
from zoneinfo import ZoneInfo, available_timezones

from pydantic import AfterValidator, BaseModel, Field, model_validator
from sqlalchemy.orm import Session as DbSession

from .models import Setting

KEY = "place"
FALLBACK = "Europe/Berlin"

known_zones = cache(available_timezones)


def _check_zone(name: str) -> str:
    if name not in known_zones():
        raise ValueError("not a time zone")
    return name


def default_zone() -> str:
    """The one of the container, until an admin chooses."""
    name = os.environ.get("TZ", "")
    return name if name in known_zones() else FALLBACK


class Place(BaseModel):
    timezone: Annotated[str, AfterValidator(_check_zone)] = Field(default_factory=default_zone)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def _both_or_none(self) -> Place:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("a position needs both")
        return self

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


def read(db: DbSession) -> Place:
    row = db.get(Setting, KEY)
    return Place.model_validate(row.value) if row else Place()


def save(db: DbSession, place: Place) -> None:
    db.merge(Setting(key=KEY, value=place.model_dump()))
    db.commit()
