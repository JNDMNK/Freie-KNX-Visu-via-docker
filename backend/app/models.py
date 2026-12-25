from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class UtcDateTime(TypeDecorator[datetime]):
    """SQLite drops time zones, so store UTC and hand back aware values."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    type_annotation_map = {  # noqa: RUF012
        datetime: UtcDateTime,
        dict[str, Any]: JSON,
    }


class User(Base):
    __tablename__ = "user"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64, collation="NOCASE"), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    totp_secret: Mapped[str | None] = mapped_column(Text)  # sealed, see secret_box.py
    totp_step: Mapped[int] = mapped_column(default=0, server_default="0")  # the last used code
    recovery_codes: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    sessions: Mapped[list[Session]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    grants: Mapped[list[ViewGrant]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Session(Base):
    __tablename__ = "session"

    # Only the hash is stored: a leaked database does not leak usable sessions.
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]

    user: Mapped[User] = relationship(back_populates="sessions")


class Setting(Base):
    __tablename__ = "setting"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]]


class PanelTestResult(Base):
    """What a wall panel reported when it opened /panel/test."""

    __tablename__ = "panel_test_result"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32), unique=True)
    client_ip: Mapped[str] = mapped_column(String(64))
    user_agent: Mapped[str] = mapped_column(String(512))
    results: Mapped[dict[str, Any]]
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)


class DriverInstance(Base):
    """One configured connection to a building system."""

    __tablename__ = "driver_instance"

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool]
    config: Mapped[dict[str, Any]]
    # Encrypted with the key from secret_box.py. Never sent to a browser.
    secrets: Mapped[str | None] = mapped_column(Text())

    datapoints: Mapped[list[Datapoint]] = relationship(
        back_populates="driver", cascade="all, delete-orphan", order_by="Datapoint.id"
    )


class Datapoint(Base):
    """A neutral value of a driver. Devices refer to its id, never to the address."""

    __tablename__ = "datapoint"
    __table_args__ = (UniqueConstraint("driver_id", "address"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    driver_id: Mapped[int] = mapped_column(ForeignKey("driver_instance.id", ondelete="CASCADE"))
    address: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200))
    value_type: Mapped[str] = mapped_column(String(16))
    unit: Mapped[str | None] = mapped_column(String(16))
    readable: Mapped[bool]
    writable: Mapped[bool]
    # Came from an ETS project, so a later import can tell that it is gone there.
    imported: Mapped[bool] = mapped_column(default=False)
    options: Mapped[dict[str, Any]]

    driver: Mapped[DriverInstance] = relationship(back_populates="datapoints")


class ProjectImport(Base):
    """The last imported ETS project: what a new import and device suggestions compare with."""

    __tablename__ = "project_import"

    driver_id: Mapped[int] = mapped_column(
        ForeignKey("driver_instance.id", ondelete="CASCADE"), primary_key=True
    )
    file_name: Mapped[str] = mapped_column(String(200))
    imported_at: Mapped[datetime]
    project: Mapped[dict[str, Any]]


class Space(Base):
    """A building, floor or room."""

    __tablename__ = "space"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The id in the ETS project, to find the same room again.
    source_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("space.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))

    position: Mapped[int] = mapped_column(default=0)
    hidden: Mapped[bool] = mapped_column(default=False)

    parent: Mapped[Space | None] = relationship(remote_side="Space.id")


class Device(Base):
    """Something a person sees and operates. Tiles and map symbols only show it."""

    __tablename__ = "device"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    space_id: Mapped[int | None] = mapped_column(ForeignKey("space.id", ondelete="SET NULL"))
    position: Mapped[int] = mapped_column(default=0)
    favorite: Mapped[bool] = mapped_column(default=False)
    hidden: Mapped[bool] = mapped_column(default=False)
    confirm: Mapped[bool] = mapped_column(default=False)  # ask before every command
    inverted: Mapped[bool] = mapped_column(default=False)  # for contacts that report 0 as open
    number: Mapped[int | None]  # of the scene, for scenes only
    # The ETS function it was suggested from, so it is not suggested twice.
    source_id: Mapped[str | None] = mapped_column(String(100))

    bindings: Mapped[list[DeviceBinding]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )


class Activity(Base):
    """One command that somebody gave. Names are copied, as they may change or go later."""

    __tablename__ = "activity"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    who: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(16))  # what `who` is: user, panel or schedule
    device: Mapped[str] = mapped_column(String(200))
    room: Mapped[str | None] = mapped_column(String(200))
    slot: Mapped[str | None] = mapped_column(String(32))  # None: a datapoint without a device
    value_type: Mapped[str] = mapped_column(String(16))
    unit: Mapped[str | None] = mapped_column(String(16))
    value: Mapped[Any] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(64))  # why it was refused


class History(Base):
    """What one datapoint measured during `step` minutes, see `history.py`."""

    __tablename__ = "history"
    __table_args__ = {"sqlite_with_rowid": False}  # noqa: RUF012

    datapoint_id: Mapped[int] = mapped_column(
        ForeignKey("datapoint.id", ondelete="CASCADE"), primary_key=True
    )
    step: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(primary_key=True)
    low: Mapped[float]
    high: Mapped[float]
    total: Mapped[float]  # of all samples, divided by their number it is the average
    samples: Mapped[int]
    last: Mapped[float]


class Schedule(Base):
    """Commands at a time of day or with the sun. Minutes count from midnight at the house."""

    __tablename__ = "schedule"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    enabled: Mapped[bool]
    days: Mapped[list[int]] = mapped_column(JSON)  # 0 = Monday
    start: Mapped[str] = mapped_column(String(16))  # time, sunrise or sunset
    minute: Mapped[int]
    offset: Mapped[int]  # minutes before or after the sun event
    earliest: Mapped[int | None]
    latest: Mapped[int | None]
    last_run_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(64))

    actions: Mapped[list[ScheduleAction]] = relationship(
        cascade="all, delete-orphan", order_by="ScheduleAction.position"
    )


class ScheduleAction(Base):
    """One command for one device. It goes when the device goes."""

    __tablename__ = "schedule_action"

    id: Mapped[int] = mapped_column(primary_key=True)
    schedule_id: Mapped[int] = mapped_column(
        ForeignKey("schedule.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    device_id: Mapped[int] = mapped_column(ForeignKey("device.id", ondelete="CASCADE"), index=True)
    slot: Mapped[str] = mapped_column(String(32))
    value: Mapped[Any] = mapped_column(JSON)

    device: Mapped[Device] = relationship()


class DeviceBinding(Base):
    __tablename__ = "device_binding"

    device_id: Mapped[int] = mapped_column(
        ForeignKey("device.id", ondelete="CASCADE"), primary_key=True
    )
    slot: Mapped[str] = mapped_column(String(32), primary_key=True)
    # No cascade: a datapoint that a device uses cannot be deleted.
    datapoint_id: Mapped[int] = mapped_column(ForeignKey("datapoint.id"), index=True)

    device: Mapped[Device] = relationship(back_populates="bindings")
    datapoint: Mapped[Datapoint] = relationship()


class FloorPlan(Base):
    """An image with symbols on it. Users see `published`, the editor changes `draft`."""

    __tablename__ = "floor_plan"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    space_id: Mapped[int | None] = mapped_column(ForeignKey("space.id", ondelete="SET NULL"))
    position: Mapped[int] = mapped_column(default=0)
    # In the database, so one file holds everything a backup needs.
    image: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    image_type: Mapped[str] = mapped_column(String(32))
    image_hash: Mapped[str] = mapped_column(String(32))
    width: Mapped[int]
    height: Mapped[int]
    # {"symbols": [...]}, checked by `plans.py`. Null: never published.
    draft: Mapped[dict[str, Any]]
    published: Mapped[dict[str, Any] | None]


class View(Base):
    """What a group of users sees: rooms, single devices and floor plans."""

    __tablename__ = "view"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(default=0)
    # Presentation only, checked by `api/views.py`. Rights never depend on it.
    settings: Mapped[dict[str, Any]]

    # Real rows and not ids in a JSON field: SQLite gives a free id to the next new device.
    spaces: Mapped[list[Space]] = relationship(secondary=lambda: ViewSpace.__table__)
    plans: Mapped[list[FloorPlan]] = relationship(secondary=lambda: ViewPlan.__table__)
    devices: Mapped[list[ViewDevice]] = relationship(cascade="all, delete-orphan")
    grants: Mapped[list[ViewGrant]] = relationship(
        back_populates="view", cascade="all, delete-orphan"
    )


class ViewSpace(Base):
    """A room or floor with everything in it, also what is added later."""

    __tablename__ = "view_space"

    view_id: Mapped[int] = mapped_column(
        ForeignKey("view.id", ondelete="CASCADE"), primary_key=True
    )
    space_id: Mapped[int] = mapped_column(
        ForeignKey("space.id", ondelete="CASCADE"), primary_key=True
    )


class ViewPlan(Base):
    __tablename__ = "view_plan"

    view_id: Mapped[int] = mapped_column(
        ForeignKey("view.id", ondelete="CASCADE"), primary_key=True
    )
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("floor_plan.id", ondelete="CASCADE"), primary_key=True
    )


class ViewDevice(Base):
    """An exception: a single device that is shown, or left out although its room is shown."""

    __tablename__ = "view_device"

    view_id: Mapped[int] = mapped_column(
        ForeignKey("view.id", ondelete="CASCADE"), primary_key=True
    )
    device_id: Mapped[int] = mapped_column(
        ForeignKey("device.id", ondelete="CASCADE"), primary_key=True
    )
    shown: Mapped[bool]


class ViewGrant(Base):
    """Lets a user see a view, and operate its devices if `operate` is set."""

    __tablename__ = "view_grant"

    view_id: Mapped[int] = mapped_column(
        ForeignKey("view.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    operate: Mapped[bool]

    view: Mapped[View] = relationship(back_populates="grants")
    user: Mapped[User] = relationship(back_populates="grants")


class Panel(Base):
    """A wall panel. Whoever knows its address may use its view, without signing in."""

    __tablename__ = "panel"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    view_id: Mapped[int] = mapped_column(ForeignKey("view.id", ondelete="CASCADE"))
    operate: Mapped[bool]
    # Only a hash, as for sessions. The address is shown once, when it is made.
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    last_seen_at: Mapped[datetime | None]

    view: Mapped[View] = relationship()
