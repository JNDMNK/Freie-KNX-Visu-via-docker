"""Importing an ETS project: upload and preview first, take over after a confirmation."""

import secrets
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..deps import DbDep, HubDep, get_admin
from ..driver_setup import find_driver
from ..knx_import import (
    Plan,
    import_project,
    last_import,
    missing_datapoints,
    open_addresses,
    project_of,
    space_paths,
)
from ..knx_project import ImportFailed, Project, ProjectAddress, read_project
from ..models import Datapoint, Device, DeviceBinding
from .knx import knx_instance, publish

router = APIRouter(prefix="/admin/knx/import", dependencies=[Depends(get_admin)])


@dataclass
class PendingImport:
    """Waits in memory for the confirmation. A newer upload replaces it."""

    token: str
    file_name: str
    project: Project


class AddressOut(BaseModel):
    address: str
    name: str
    dpt: str | None


class ChangeOut(BaseModel):
    subject: str
    field: str
    old: str
    new: str


class ImportPreview(BaseModel):
    token: str
    project_name: str
    addresses: int
    new: list[AddressOut]
    changed: list[ChangeOut]
    missing: list[AddressOut]
    affected: list[str]  # devices that use a missing address
    open: list[AddressOut]
    spaces: list[str]
    new_spaces: list[str]
    missing_spaces: list[str]
    functions: int


class ImportStatus(BaseModel):
    file_name: str | None
    imported_at: datetime | None
    missing: list[AddressOut]
    affected: list[str]  # devices that use a missing address
    open: list[AddressOut]


class Confirmation(BaseModel):
    token: str = Field(max_length=64)


def _addresses(items: list[ProjectAddress]) -> list[AddressOut]:
    return [AddressOut(address=item.address, name=item.name, dpt=item.dpt) for item in items]


def _points(items: list[Datapoint]) -> list[AddressOut]:
    return [
        AddressOut(address=item.address, name=item.name, dpt=item.options.get("dpt"))
        for item in items
    ]


def _affected(db: DbSession, missing: list[Datapoint]) -> list[str]:
    ids = [point.id for point in missing]
    devices = select(Device).where(Device.bindings.any(DeviceBinding.datapoint_id.in_(ids)))
    return [device.name for device in db.scalars(devices.order_by(Device.name))]


def _preview(pending: PendingImport, plan: Plan, affected: list[str]) -> ImportPreview:
    return ImportPreview(
        token=pending.token,
        project_name=pending.project.name or pending.file_name,
        addresses=len(pending.project.addresses),
        new=_addresses(plan.new),
        changed=[ChangeOut.model_validate(vars(change)) for change in plan.changed],
        missing=_points(plan.missing),
        affected=affected,
        open=_addresses(plan.open),
        spaces=list(space_paths(pending.project)),
        new_spaces=plan.new_spaces,
        missing_spaces=plan.missing_spaces,
        functions=len(pending.project.functions),
    )


@router.get("")
def read_status(db: DbDep) -> ImportStatus:
    instance = find_driver(db, "knx")
    record = last_import(db, instance) if instance else None
    if instance is None or record is None:
        return ImportStatus(file_name=None, imported_at=None, missing=[], affected=[], open=[])
    project = project_of(record)
    missing = missing_datapoints(instance, project)
    return ImportStatus(
        file_name=record.file_name,
        imported_at=record.imported_at,
        missing=_points(missing),
        affected=_affected(db, missing),
        open=_addresses(open_addresses(instance, project)),
    )


@router.post("")
async def upload(request: Request, db: DbDep, file_name: str = "") -> ImportPreview:
    """The file is the whole body. Nothing is stored before `/apply`."""
    password = unquote(request.headers.get("x-project-password", ""))[:256]
    async with request.app.state.import_lock:  # one at a time, as big projects need memory
        with tempfile.TemporaryDirectory(prefix="knx-visu-") as folder:
            path = Path(folder) / "upload"
            with path.open("wb") as file:
                async for chunk in request.stream():
                    file.write(chunk)
            try:
                project = await read_project(path, password)
            except ImportFailed as error:
                raise HTTPException(422, str(error)) from None
        pending = PendingImport(secrets.token_urlsafe(16), file_name.strip()[:200], project)
        async with request.app.state.driver_lock:
            plan = import_project(db, knx_instance(db), project, pending.file_name)
            preview = _preview(pending, plan, _affected(db, plan.missing))
            db.rollback()
        request.app.state.pending_import = pending
        return preview


@router.post("/apply")
async def apply(body: Confirmation, request: Request, db: DbDep, hub: HubDep) -> ImportStatus:
    async with request.app.state.driver_lock:
        pending: PendingImport | None = request.app.state.pending_import
        if pending is None or pending.token != body.token:
            raise HTTPException(409, "import_expired")
        instance = knx_instance(db)
        import_project(db, instance, pending.project, pending.file_name)
        publish(db, hub, instance)
        request.app.state.pending_import = None
    return read_status(db)


@router.delete("", status_code=204)
def discard(request: Request) -> None:
    request.app.state.pending_import = None
