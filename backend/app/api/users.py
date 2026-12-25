"""Managing users and their rights, and changing the own password."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .. import two_factor
from ..deps import DbDep, HubDep, OptionalSessionDep, announce_change, get_admin, get_user
from ..models import Session, User, View, ViewGrant
from ..security import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    LoginLimiter,
    hash_password,
    verify_password,
)
from .auth import Username

router = APIRouter()
admin = APIRouter(
    prefix="/admin/users", dependencies=[Depends(get_admin), Depends(announce_change)]
)

type NewPassword = Annotated[
    str, Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
]
AdminDep = Annotated[User, Depends(get_admin)]


class Grant(BaseModel):
    view_id: int
    operate: bool


class UserIn(BaseModel):
    username: Username
    role: Literal["admin", "user"]
    grants: list[Grant] = Field(default=[], max_length=1000)
    password: NewPassword | None = None  # None keeps the old one


class NewUser(UserIn):
    password: NewPassword


class UserOut(BaseModel):
    id: int
    username: str
    role: str
    grants: list[Grant]
    two_factor: bool


class PasswordChange(BaseModel):
    current: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new: NewPassword


def _out(user: User) -> UserOut:
    grants = [Grant(view_id=grant.view_id, operate=grant.operate) for grant in user.grants]
    return UserOut(
        id=user.id,
        username=user.username,
        role=user.role,
        grants=grants,
        two_factor=user.totp_secret is not None,
    )


def _get(db: DbSession, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "not_found")
    return user


def _fill(db: DbSession, user: User, body: UserIn) -> None:
    taken = db.scalar(select(User).where(User.username == body.username))
    if taken is not None and taken is not user:
        raise HTTPException(409, "username_taken")
    user.username, user.role = body.username, body.role
    wanted = {grant.view_id: grant.operate for grant in body.grants}
    known = set(db.scalars(select(View.id).where(View.id.in_(wanted))))
    old = {grant.view_id: grant for grant in user.grants}
    grants = []
    for view_id in known:
        grant = old.get(view_id) or ViewGrant(view_id=view_id)
        grant.operate = wanted[view_id]
        grants.append(grant)
    user.grants = grants


def sign_out(db: DbSession, user: User, keep: Session | None = None) -> list[str]:
    """Ends the sessions of a user. The caller closes the live connections after the commit."""
    ended = [session for session in user.sessions if session is not keep]
    for session in ended:
        db.delete(session)
    return [session.token_hash for session in ended]


@admin.get("")
def read_users(db: DbDep) -> list[UserOut]:
    return [_out(user) for user in db.scalars(select(User).order_by(User.username))]


@admin.post("", status_code=201)
def add_user(body: NewUser, db: DbDep) -> UserOut:
    user = User(password_hash=hash_password(body.password))
    with db.no_autoflush:
        _fill(db, user, body)
    db.add(user)
    db.commit()
    return _out(user)


# These run in the event loop, as the hub belongs to it.


@admin.put("/{user_id}")
async def change_user(
    user_id: int, body: UserIn, me: AdminDep, current: OptionalSessionDep, db: DbDep, hub: HubDep
) -> UserOut:
    user = _get(db, user_id)
    if user is me and body.role != "admin":
        raise HTTPException(409, "own_account")  # so there is always an admin left
    ended: list[str] = []
    if body.password is not None:
        user.password_hash = hash_password(body.password)
    if body.password is not None or body.role != user.role:
        ended = sign_out(db, user, keep=current)
    _fill(db, user, body)
    db.commit()
    for key in ended:
        hub.end_session(key)
    return _out(user)


@admin.delete("/{user_id}", status_code=204)
async def delete_user(user_id: int, me: AdminDep, db: DbDep, hub: HubDep) -> None:
    user = _get(db, user_id)
    if user is me:
        raise HTTPException(409, "own_account")
    ended = [session.token_hash for session in user.sessions]
    db.delete(user)
    db.commit()
    for key in ended:
        hub.end_session(key)


@admin.delete("/{user_id}/two-factor", status_code=204)
def reset_two_factor(user_id: int, db: DbDep) -> None:
    """For somebody who lost the phone and the recovery codes."""
    two_factor.switch_off(_get(db, user_id))
    db.commit()


router.include_router(admin)


def check_password(request: Request, user: User, password: str) -> None:
    limiter: LoginLimiter = request.app.state.login_limiter
    key = f"password|{user.id}"
    if wait := limiter.retry_after(key):
        raise HTTPException(429, "too_many_attempts", headers={"Retry-After": str(wait)})
    if not verify_password(user, password):
        limiter.record_failure(key)
        raise HTTPException(422, "wrong_password")
    limiter.reset(key)


@router.put("/password", status_code=204)
async def change_password(
    body: PasswordChange,
    request: Request,
    user: Annotated[User, Depends(get_user)],
    session: OptionalSessionDep,
    db: DbDep,
    hub: HubDep,
) -> None:
    """Signs the user out everywhere else."""
    check_password(request, user, body.current)
    user.password_hash = hash_password(body.new)
    ended = sign_out(db, user, keep=session)
    db.commit()
    for token_hash in ended:
        hub.end_session(token_hash)
