from datetime import datetime
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .. import update_check
from ..deps import DbDep, HubDep, SettingsDep, get_admin
from ..driver_setup import find_driver, set_simulator_enabled
from ..drivers.base import DriverError
from ..drivers.simulator import SimulatorDriver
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


class SimulatorState(BaseModel):
    enabled: bool


class SimulatorAction(BaseModel):
    action: Literal["interrupt", "restore", "wall_switch"]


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


@router.get("/simulator")
def read_simulator(db: DbDep) -> SimulatorState:
    instance = find_driver(db, "simulator")
    return SimulatorState(enabled=instance is not None and instance.enabled)


@router.put("/simulator")
async def configure_simulator(
    body: SimulatorState, request: Request, db: DbDep, hub: HubDep
) -> SimulatorState:
    async with request.app.state.driver_lock:
        await set_simulator_enabled(db, hub, request.app.state.secret_box, body.enabled)
    return body


@router.post("/simulator/action", status_code=204)
async def run_simulator_action(body: SimulatorAction, db: DbDep, hub: HubDep) -> None:
    """Things that happen in the house without the app."""
    instance = find_driver(db, "simulator")
    driver = hub.driver(instance.id) if instance else None
    if not isinstance(driver, SimulatorDriver):
        raise HTTPException(409, "simulator_off")
    match body.action:
        case "interrupt":
            driver.interrupt()
        case "restore":
            driver.restore()
        case "wall_switch":
            try:
                driver.press_wall_switch()
            except DriverError:
                raise HTTPException(409, "not_connected") from None
