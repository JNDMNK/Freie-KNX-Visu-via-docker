"""Managing wall panels. Their pages are in `panel/`."""

import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select

from ..deps import DbDep, HubDep, announce_change, get_admin
from ..models import FloorPlan, Panel, View
from ..panel.pages import Home, render, scaled_plan
from ..security import hash_token
from .rooms import Name

router = APIRouter(
    prefix="/admin/panels", dependencies=[Depends(get_admin), Depends(announce_change)]
)


class PanelIn(BaseModel):
    name: Name
    view_id: int
    operate: bool


class PanelOut(PanelIn):
    id: int
    last_seen_at: datetime | None


class NewKey(PanelOut):
    """The only answer that ever contains the key."""

    key: str


def _out(panel: Panel) -> PanelOut:
    return PanelOut(
        id=panel.id,
        name=panel.name,
        view_id=panel.view_id,
        operate=panel.operate,
        last_seen_at=panel.last_seen_at,
    )


def _get(db: DbDep, panel_id: int) -> Panel:
    panel = db.get(Panel, panel_id)
    if panel is None:
        raise HTTPException(404, "not_found")
    return panel


def _fill(db: DbDep, panel: Panel, body: PanelIn) -> None:
    if db.get(View, body.view_id) is None:
        raise HTTPException(422, "view_missing")
    panel.name, panel.view_id, panel.operate = body.name, body.view_id, body.operate


def _with_new_key(db: DbDep, panel: Panel) -> NewKey:
    key = secrets.token_urlsafe(32)
    panel.key_hash = hash_token(key)
    db.add(panel)
    db.commit()
    return NewKey(**_out(panel).model_dump(), key=key)


@router.get("")
def read_panels(db: DbDep) -> list[PanelOut]:
    return [_out(panel) for panel in db.scalars(select(Panel).order_by(Panel.name, Panel.id))]


@router.post("", status_code=201)
def add_panel(body: PanelIn, db: DbDep) -> NewKey:
    panel = Panel()
    _fill(db, panel, body)
    return _with_new_key(db, panel)


@router.post("/{panel_id}/key")
def renew_key(panel_id: int, db: DbDep) -> NewKey:
    """The old address stops working at once."""
    return _with_new_key(db, _get(db, panel_id))


@router.put("/{panel_id}")
def change_panel(panel_id: int, body: PanelIn, db: DbDep) -> PanelOut:
    panel = _get(db, panel_id)
    _fill(db, panel, body)
    db.commit()
    return _out(panel)


@router.delete("/{panel_id}", status_code=204)
def delete_panel(panel_id: int, db: DbDep) -> None:
    db.delete(_get(db, panel_id))
    db.commit()


# The preview in the editor of a view: the real page, without a live connection.


@router.get("/preview/{view_id}")
async def preview(view_id: int, request: Request, db: DbDep, hub: HubDep) -> Response:
    view = db.get(View, view_id)
    if view is None:
        raise HTTPException(404, "not_found")
    base = f"/api/admin/panels/preview/{view_id}"
    return render(request, Home(db, view, operate=True), hub, base)


@router.get("/preview/{view_id}/plan/{plan_id}")
def preview_plan(view_id: int, plan_id: int, w: int, db: DbDep) -> Response:
    plan = db.get(FloorPlan, plan_id)
    if plan is None:
        raise HTTPException(404, "not_found")
    return scaled_plan(plan, w)
