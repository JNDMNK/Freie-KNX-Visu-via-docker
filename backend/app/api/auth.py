from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session as DbSession

from .. import place, remote_access, two_factor
from ..deps import (
    ClientDep,
    DbDep,
    HubDep,
    OptionalSessionDep,
    SettingsDep,
    cookie_name,
    require_local,
)
from ..models import User
from ..network import Client
from ..security import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    SESSION_LIFETIME,
    LoginLimiter,
    create_session,
    hash_password,
    verify_password,
)
from . import guide

router = APIRouter()

Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class UserOut(BaseModel):
    username: str
    role: Literal["admin", "user"]


class SessionState(BaseModel):
    setup_required: bool
    user: UserOut | None
    version: str | None
    timezone: str | None  # of the house, for every time shown


class SetupIn(BaseModel):
    username: Username
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class LoginIn(BaseModel):
    username: Username
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    code: str | None = Field(default=None, max_length=32)


def setup_required(db: DbSession) -> bool:
    return db.scalar(select(func.count()).select_from(User)) == 0


def _state(db: DbSession, user: User, version: str) -> SessionState:
    return SessionState(
        setup_required=False,
        user=UserOut.model_validate({"username": user.username, "role": user.role}),
        version=version,
        timezone=place.read(db).timezone,
    )


def _set_cookie(response: Response, client: Client, token: str) -> None:
    response.set_cookie(
        cookie_name(client),
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/",
        secure=client.is_https,
        httponly=True,
        samesite="lax",
    )


@router.get("/session")
def read_session(session: OptionalSessionDep, db: DbDep, settings: SettingsDep) -> SessionState:
    if session is None:
        return SessionState(
            setup_required=setup_required(db), user=None, version=None, timezone=None
        )
    return _state(db, session.user, settings.version)


@router.post("/setup", status_code=201, dependencies=[Depends(require_local)])
def create_first_admin(
    body: SetupIn, response: Response, client: ClientDep, db: DbDep, settings: SettingsDep
) -> SessionState:
    password_hash = hash_password(body.password)
    # Take the write lock before counting, so two parallel requests cannot both win.
    db.execute(text("BEGIN IMMEDIATE"))
    if not setup_required(db):
        raise HTTPException(409, "already_set_up")
    user = User(username=body.username, password_hash=password_hash, role="admin")
    db.add(user)
    guide.begin(db)
    token = create_session(db, user)
    db.commit()
    _set_cookie(response, client, token)
    return _state(db, user, settings.version)


@router.post("/login")
def login(
    body: LoginIn,
    request: Request,
    response: Response,
    client: ClientDep,
    db: DbDep,
    settings: SettingsDep,
) -> SessionState:
    by_user: LoginLimiter = request.app.state.login_limiter
    by_ip: LoginLimiter = request.app.state.login_ip_limiter
    user_key = f"{client.ip}|{body.username.lower()}"

    wait = max(by_user.retry_after(user_key), by_ip.retry_after(client.ip))
    if wait:
        raise HTTPException(429, "too_many_attempts", headers={"Retry-After": str(wait)})
    # Count first and forgive on success: parallel guesses must not slip through
    # while the slow password check is still running.
    by_user.record_failure(user_key)
    by_ip.record_failure(client.ip)

    user = db.scalar(select(User).where(User.username == body.username))
    if not verify_password(user, body.password) or user is None:
        raise HTTPException(401, "invalid_credentials")
    if user.totp_secret is not None:
        if not body.code:
            raise HTTPException(401, "code_required")
        # For the account as a whole: guessing from many addresses must not help.
        code_key = f"code|{user.id}"
        if wait := by_user.retry_after(code_key):
            raise HTTPException(429, "too_many_attempts", headers={"Retry-After": str(wait)})
        by_user.record_failure(code_key)
        if not two_factor.use_code(db, request.app.state.secret_box, user, body.code):
            raise HTTPException(401, "wrong_code")
        by_user.reset(code_key)
    elif user.role == "admin" and client.via_proxy and remote_access.read(db).admins_need_code:
        raise HTTPException(403, "two_factor_needed")
    by_user.reset(user_key)
    by_ip.reset(client.ip)

    token = create_session(db, user)
    db.commit()
    _set_cookie(response, client, token)
    return _state(db, user, settings.version)


@router.post("/logout", status_code=204)
async def logout(
    response: Response, session: OptionalSessionDep, client: ClientDep, db: DbDep, hub: HubDep
) -> None:
    if session is not None:
        key = session.token_hash
        db.delete(session)
        db.commit()
        hub.end_session(key)
    response.delete_cookie(
        cookie_name(client), path="/", secure=client.is_https, httponly=True, samesite="lax"
    )
