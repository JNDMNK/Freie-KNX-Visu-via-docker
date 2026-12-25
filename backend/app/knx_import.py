"""Compares an ETS project with what the app has, and takes over what is new.

A second import must not undo work: datapoints and spaces keep their ids, nothing is deleted, and
a name changed in the app stays unless the project changed it too since the last import.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .drivers.knx_dpt import Codec, codec_for
from .knx_project import Project, ProjectAddress
from .models import Datapoint, DriverInstance, ProjectImport, Space, utcnow

STATUS_NAME = re.compile(r"status|rückm|rueckm|\brm\b|\bist\b|istwert|zustand|feedback", re.I)
MEASURED_TYPES = {"9", "12", "13", "14"}


@dataclass
class Change:
    subject: str
    field: str  # "name" or "dpt"
    old: str
    new: str


@dataclass
class Plan:
    new: list[ProjectAddress] = field(default_factory=list)
    changed: list[Change] = field(default_factory=list)
    missing: list[Datapoint] = field(default_factory=list)
    # Addresses the app cannot use yet: the type is missing or unknown.
    open: list[ProjectAddress] = field(default_factory=list)
    new_spaces: list[str] = field(default_factory=list)
    missing_spaces: list[str] = field(default_factory=list)


def last_import(db: DbSession, instance: DriverInstance) -> ProjectImport | None:
    return db.scalar(select(ProjectImport).where(ProjectImport.driver_id == instance.id))


def project_of(record: ProjectImport | None) -> Project:
    return Project.model_validate(record.project) if record else Project(addresses=[])


def address_rooms(project: Project) -> dict[str, list[str]]:
    """The names of the rooms in which each address is used."""
    names = {space.id: space.name for space in project.spaces}
    found: dict[str, set[str]] = {
        address.address: {names[space] for space in address.spaces if names.get(space)}
        for address in project.addresses
    }
    for function in project.functions:
        for item in function.addresses:
            if name := names.get(function.space):
                found.setdefault(item.address, set()).add(name)
    return {address: sorted(rooms) for address, rooms in found.items() if rooms}


def _codec(address: ProjectAddress | None) -> Codec | None:
    return codec_for(address.dpt) if address and address.dpt else None


def missing_datapoints(instance: DriverInstance, project: Project) -> list[Datapoint]:
    present = {address.address for address in project.addresses}
    return [
        point for point in instance.datapoints if point.imported and point.address not in present
    ]


def open_addresses(instance: DriverInstance, project: Project) -> list[ProjectAddress]:
    known = {point.address for point in instance.datapoints}
    return [
        address
        for address in project.addresses
        if address.address not in known and _codec(address) is None
    ]


def import_project(
    db: DbSession,
    instance: DriverInstance,
    project: Project,
    file_name: str,
    now: datetime | None = None,
) -> Plan:
    """Changes the session. The caller commits, or rolls back when it only wants the plan."""
    record = last_import(db, instance)
    before = project_of(record)
    plan = Plan()
    _import_addresses(instance, before, project, plan)
    if project.spaces:  # a list of addresses knows nothing about rooms
        _import_spaces(db, before, project, plan)
    else:
        project = project.model_copy(
            update={"spaces": before.spaces, "functions": before.functions}
        )
    plan.missing = missing_datapoints(instance, project)
    plan.open = open_addresses(instance, project)

    if record is None:
        record = ProjectImport(driver_id=instance.id)
        db.add(record)
    record.file_name = file_name
    record.imported_at = now or utcnow()
    record.project = project.model_dump(mode="json")
    return plan


def _import_addresses(
    instance: DriverInstance, before: Project, project: Project, plan: Plan
) -> None:
    points = {point.address: point for point in instance.datapoints}
    previous = {address.address: address for address in before.addresses}
    roles = {ref.address: ref.role for item in project.functions for ref in item.addresses}
    for address in project.addresses:
        point, old, codec = (
            points.get(address.address),
            previous.get(address.address),
            _codec(address),
        )
        if point:
            point.imported = True
            if old and address.name and address.name not in (old.name, point.name):
                plan.changed.append(Change(address.address, "name", point.name, address.name))
                point.name = address.name
            current = str(point.options.get("dpt", ""))
            if codec and old and address.dpt != old.dpt and codec.dpt != current:
                plan.changed.append(Change(address.address, "dpt", current, codec.dpt))
                _set_type(point, codec)
        elif codec and _codec(old) is None:  # otherwise the admin deleted it on purpose
            readable, writable = guess_use(address, roles.get(address.address, ""))
            point = Datapoint(
                address=address.address,
                name=address.name or address.address,
                readable=readable,
                writable=writable,
                imported=True,
            )
            _set_type(point, codec)
            instance.datapoints.append(point)
            plan.new.append(address)


def _set_type(point: Datapoint, codec: Codec) -> None:
    point.value_type = codec.value_type
    point.unit = codec.unit
    point.options = {"dpt": codec.dpt}


def guess_use(address: ProjectAddress, role: str) -> tuple[bool, bool]:
    """Whether an address reports a status (readable) or takes commands (writable)."""
    status, command, both = (True, False), (False, True), (True, True)
    if role.startswith(("Info", "Current", "Status")) or STATUS_NAME.search(address.name):
        return status
    if address.objects:
        if any(item.read and item.write for item in address.objects):
            return both
        if any(item.read for item in address.objects):
            return status
        return command if any(item.write for item in address.objects) else status
    return status if (address.dpt or "").split(".")[0] in MEASURED_TYPES else command


def _import_spaces(db: DbSession, before: Project, project: Project, plan: Plan) -> None:
    spaces = {space.source_id: space for space in db.scalars(select(Space)) if space.source_id}
    previous = {space.id: space for space in before.spaces}
    last_position = max((space.position for space in spaces.values()), default=0)
    for item in project.spaces:  # parents come before their children
        space, old = spaces.get(item.id), previous.get(item.id)
        parent = spaces.get(item.parent) if item.parent else None
        if space is None:
            if old:
                continue  # deleted in the app
            space = Space(
                source_id=item.id,
                kind=item.type.lower(),
                name=item.name,
                parent=parent,
                position=last_position + len(plan.new_spaces) + 1,
            )
            db.add(space)
            spaces[item.id] = space
            plan.new_spaces.append(item.name)
        elif old:
            if item.name and item.name not in (old.name, space.name):
                plan.changed.append(Change(space.name, "name", space.name, item.name))
                space.name = item.name
            if item.parent != old.parent:
                space.parent = parent
    present = {item.id for item in project.spaces}
    plan.missing_spaces = [space.name for key, space in spaces.items() if key not in present]


def space_paths(project: Project) -> Iterator[str]:
    """Every space with its parents, for showing the structure: Haus / EG / Küche."""
    paths: dict[str, str] = {}
    for space in project.spaces:
        parent = paths.get(space.parent or "")
        paths[space.id] = f"{parent} / {space.name}" if parent else space.name
        yield paths[space.id]
