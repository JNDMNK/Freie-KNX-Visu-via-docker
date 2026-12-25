"""Backup and restore for admins, and moving to a new installation at its first start."""

import asyncio
from collections.abc import Callable
from datetime import datetime
from typing import Annotated
from urllib.parse import unquote

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DbSession
from starlette.concurrency import run_in_threadpool

from .. import backup, remote_access
from ..deps import DbDep, SettingsDep, get_admin, require_local
from ..driver_setup import start_enabled
from ..live import LiveHub
from ..models import User, utcnow
from ..secret_box import SecretBox
from ..security import MAX_PASSWORD_LENGTH
from .auth import setup_required
from .users import check_password

router = APIRouter()

type Password = Annotated[str, Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)]
type HeaderText = Annotated[str, Header(max_length=2000)]
AdminDep = Annotated[User, Depends(get_admin)]


class BackupIn(BaseModel):
    password: Password  # of the own account
    file_password: str = Field(min_length=backup.MIN_FILE_PASSWORD, max_length=MAX_PASSWORD_LENGTH)


class StoredIn(BaseModel):
    password: Password
    name: str = Field(max_length=200)


class StoredOut(BaseModel):
    name: str
    reason: str
    created_at: datetime
    size: int


@router.get("/admin/backups", dependencies=[Depends(get_admin)])
def read_backups(settings: SettingsDep) -> list[StoredOut]:
    return [
        StoredOut.model_validate(item, from_attributes=True) for item in backup.stored(settings)
    ]


@router.post("/admin/backups")
async def download_backup(
    body: BackupIn, request: Request, user: AdminDep, settings: SettingsDep
) -> Response:
    await run_in_threadpool(check_password, request, user, body.password)
    async with request.app.state.import_lock:  # one at a time, as it needs memory
        content = await run_in_threadpool(
            backup.create, settings, request.app.state.secret_box, body.file_password
        )
    name = f"knx-visu-{utcnow():%Y-%m-%d}.knxvisu"
    return Response(
        content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


async def _restore(app: FastAPI, load: Callable[[], tuple[bytes, SecretBox]]) -> None:
    """Everything stands still meanwhile. If it fails, the old data goes on as before."""
    hub: LiveHub = app.state.live
    box: SecretBox = app.state.secret_box
    async with app.state.import_lock, app.state.driver_lock:
        try:
            database, old_box = await run_in_threadpool(load)
            await hub.stop()
            try:
                await run_in_threadpool(backup.restore, app.state.settings, box, database, old_box)
            finally:
                app.state.engine.dispose()
                with DbSession(app.state.engine) as db:
                    remote_access.apply(app, remote_access.read(db))
                await start_enabled(app.state.engine, hub, box)
        except backup.BackupInvalid as problem:
            raise HTTPException(422, str(problem)) from None
        app.state.pending_import = None
    hub.structure_changed()
    hub.end_all_sessions()


async def _upload(request: Request, password: str, is_first: bool = False) -> None:
    content = await request.body()

    def load() -> tuple[bytes, SecretBox]:
        if is_first:  # somebody may have been faster while the file was on its way
            with DbSession(request.app.state.engine) as db:
                if not setup_required(db):
                    raise HTTPException(409, "already_set_up")
        return backup.unpack(content, unquote(password)[:MAX_PASSWORD_LENGTH])

    # Not cancelled when the browser goes away in the middle.
    await asyncio.shield(_restore(request.app, load))


@router.post("/admin/backups/restore", status_code=204)
async def restore_stored(body: StoredIn, request: Request, user: AdminDep, db: DbDep) -> None:
    await run_in_threadpool(check_password, request, user, body.password)
    db.close()
    app = request.app

    def load() -> tuple[bytes, SecretBox]:
        return backup.read_stored(app.state.settings, body.name), app.state.secret_box

    await asyncio.shield(_restore(app, load))


@router.post("/admin/backups/upload", status_code=204)
async def restore_upload(
    request: Request,
    user: AdminDep,
    db: DbDep,
    x_password: HeaderText,
    x_file_password: HeaderText,
) -> None:
    await run_in_threadpool(check_password, request, user, unquote(x_password))
    db.close()
    await _upload(request, x_file_password)


@router.post("/setup/restore", status_code=204, dependencies=[Depends(require_local)])
async def restore_first(request: Request, db: DbDep, x_file_password: HeaderText) -> None:
    """Moving to a new server: only while there is no account at all."""
    if not setup_required(db):
        raise HTTPException(409, "already_set_up")
    db.close()
    await _upload(request, x_file_password, is_first=True)
