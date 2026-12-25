"""Floor plans: showing them to users, and uploading and editing them as an admin."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession
from starlette.concurrency import run_in_threadpool

from ..access import can_see_plan
from ..deps import DbDep, announce_change, get_admin, get_user
from ..models import Device, FloorPlan, Space, User
from ..plans import (
    BadImage,
    Layout,
    Picture,
    Visible,
    drop_symbols,
    read_picture,
    set_picture,
    symbols_of,
)
from .home import PlanOut, plan_out
from .rooms import Name, Order, reorder

router = APIRouter()
admin = APIRouter(
    prefix="/admin/plans", dependencies=[Depends(get_admin), Depends(announce_change)]
)


class PlanIn(BaseModel):
    name: Name
    space_id: int | None = None


class AdminPlanOut(PlanOut):
    """`symbols` is the draft here."""

    published: bool
    changed: bool = Field(description="The draft differs from what users see")


def _admin_out(db: DbSession, plan: FloorPlan) -> AdminPlanOut:
    everything = Visible(
        devices=set(db.scalars(select(Device.id))),
        plans=set(db.scalars(select(FloorPlan.id))),
        spaces=set(db.scalars(select(Space.id))),
    )
    symbols = [symbol for symbol in symbols_of(plan.draft) if everything.shows(symbol)]
    return AdminPlanOut(
        **plan_out(plan, symbols).model_dump(),
        published=plan.published is not None,
        changed=plan.draft != plan.published,
    )


def _get(db: DbSession, plan_id: int) -> FloorPlan:
    plan = db.get(FloorPlan, plan_id)
    if plan is None:
        raise HTTPException(404, "not_found")
    return plan


def _plans(db: DbSession) -> list[FloorPlan]:
    return list(db.scalars(select(FloorPlan).order_by(FloorPlan.position, FloorPlan.id)))


@router.get("/plans/{plan_id}/image")
def read_image(
    plan_id: int, request: Request, db: DbDep, user: Annotated[User, Depends(get_user)]
) -> Response:
    plan = _get(db, plan_id)
    if not can_see_plan(db, user, plan):
        raise HTTPException(404, "not_found")
    # The browser may keep the picture but asks every time, so a withdrawn right counts at once.
    etag = f'"{plan.image_hash}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(plan.image, media_type=plan.image_type, headers=headers)


@admin.get("")
def read_plans(db: DbDep) -> list[AdminPlanOut]:
    return [_admin_out(db, plan) for plan in _plans(db)]


async def _picture(request: Request) -> Picture:
    """The picture is the whole body."""
    content = await request.body()
    async with request.app.state.import_lock:  # one at a time, as big pictures need memory
        try:
            return await run_in_threadpool(read_picture, content)
        except BadImage:
            raise HTTPException(422, "image_invalid") from None


@admin.post("/image", status_code=201)
async def add_plan(name: Name, request: Request, db: DbDep) -> AdminPlanOut:
    position = (db.scalar(select(func.max(FloorPlan.position))) or 0) + 1
    plan = FloorPlan(name=name, position=position, draft=Layout().model_dump(), published=None)
    set_picture(plan, await _picture(request))
    db.add(plan)
    db.commit()
    return _admin_out(db, plan)


@admin.put("/{plan_id}/image")
async def change_image(plan_id: int, request: Request, db: DbDep) -> AdminPlanOut:
    """Symbols keep their place, as it is relative to the picture."""
    plan = _get(db, plan_id)
    set_picture(plan, await _picture(request))
    db.commit()
    return _admin_out(db, plan)


@admin.put("/order", status_code=204)
def order_plans(body: Order, db: DbDep) -> None:
    reorder(_plans(db), body.ids)
    db.commit()


@admin.put("/{plan_id}")
def change_plan(plan_id: int, body: PlanIn, db: DbDep) -> AdminPlanOut:
    plan = _get(db, plan_id)
    if body.space_id is not None and db.get(Space, body.space_id) is None:
        raise HTTPException(422, "space_invalid")
    plan.name, plan.space_id = body.name, body.space_id
    db.commit()
    return _admin_out(db, plan)


@admin.put("/{plan_id}/draft")
def save_draft(plan_id: int, body: Layout, db: DbDep) -> AdminPlanOut:
    plan = _get(db, plan_id)
    plan.draft = body.model_dump()
    db.commit()
    return _admin_out(db, plan)


@admin.post("/{plan_id}/publish")
def publish(plan_id: int, db: DbDep) -> AdminPlanOut:
    plan = _get(db, plan_id)
    plan.published = plan.draft
    db.commit()
    return _admin_out(db, plan)


@admin.post("/{plan_id}/discard")
def discard(plan_id: int, db: DbDep) -> AdminPlanOut:
    """Back to what users see."""
    plan = _get(db, plan_id)
    if plan.published is None:
        raise HTTPException(409, "not_published")
    plan.draft = plan.published
    db.commit()
    return _admin_out(db, plan)


@admin.delete("/{plan_id}", status_code=204)
def delete_plan(plan_id: int, db: DbDep) -> None:
    plan = _get(db, plan_id)
    drop_symbols(db, "plan_id", plan_id)
    db.delete(plan)
    db.commit()


router.include_router(admin)
