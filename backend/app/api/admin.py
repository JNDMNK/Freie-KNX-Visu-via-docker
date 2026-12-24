from datetime import datetime
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .. import update_check
from ..deps import DbDep, SettingsDep, get_admin
from ..models import PanelTestResult

router = APIRouter(prefix="/admin", dependencies=[Depends(get_admin)])


class UpdateStatus(BaseModel):
    enabled: bool
    current_version: str
    latest_version: str | None
    update_available: bool
    notes: str | None
    release_url: str | None
    checked_at: datetime | None
    error: str | None
    scan_active: bool | None


class UpdateConfig(BaseModel):
    enabled: bool


class PanelTestOut(BaseModel):
    run_id: str
    client_ip: str
    user_agent: str
    results: dict[str, Any]
    started_at: datetime
    last_seen_at: datetime


def _update_status(db: DbSession, current: str) -> UpdateStatus:
    state = update_check.read_state(db)
    latest = state.get("latest_version")
    newer = update_check.is_newer(latest, current)
    return UpdateStatus(
        enabled=update_check.is_enabled(db),
        current_version=current,
        latest_version=latest,
        update_available=newer,
        notes=state.get("notes") if newer else None,
        release_url=(
            f"https://github.com/{update_check.REPOSITORY}/releases/tag/v{latest}"
            if newer
            else None
        ),
        checked_at=state.get("checked_at"),
        error=state.get("error"),
        scan_active=state.get("scan_active"),
    )


@router.get("/updates")
def read_updates(db: DbDep, settings: SettingsDep) -> UpdateStatus:
    return _update_status(db, settings.version)


@router.put("/updates")
def configure_updates(body: UpdateConfig, db: DbDep, settings: SettingsDep) -> UpdateStatus:
    update_check.set_enabled(db, body.enabled)
    return _update_status(db, settings.version)


@router.post("/updates/check")
async def check_updates(request: Request, db: DbDep, settings: SettingsDep) -> UpdateStatus:
    async with httpx.AsyncClient() as client:
        await update_check.check_now(request.app.state.engine, client)
    return _update_status(db, settings.version)


@router.get("/panel-tests")
def read_panel_tests(db: DbDep) -> list[PanelTestOut]:
    rows = db.scalars(select(PanelTestResult).order_by(PanelTestResult.last_seen_at.desc()))
    return [PanelTestOut.model_validate(row, from_attributes=True) for row in rows]
