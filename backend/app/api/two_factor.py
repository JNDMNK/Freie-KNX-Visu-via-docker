"""Setting up the second step of signing in for the own account."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import two_factor
from ..deps import DbDep, HubDep, OptionalSessionDep, get_user
from ..models import User
from ..security import MAX_PASSWORD_LENGTH
from .users import check_password, sign_out

router = APIRouter(prefix="/two-factor")
UserDep = Annotated[User, Depends(get_user)]


class Confirmed(BaseModel):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class Enable(Confirmed):
    secret: str = Field(pattern=r"^[A-Z2-7]{32}$")
    code: str = Field(max_length=32)


class Status(BaseModel):
    enabled: bool
    recovery_codes: int


class Start(BaseModel):
    secret: str
    picture: str


class RecoveryCodes(BaseModel):
    codes: list[str]


@router.get("")
def read_status(user: UserDep) -> Status:
    return Status(enabled=user.totp_secret is not None, recovery_codes=len(user.recovery_codes))


@router.post("/start")
def start(user: UserDep) -> Start:
    """Nothing is stored until a code proves that the app has the secret."""
    secret = two_factor.new_secret()
    return Start(secret=secret, picture=two_factor.picture(secret, user.username))


@router.post("")
async def enable(
    body: Enable,
    request: Request,
    user: UserDep,
    session: OptionalSessionDep,
    db: DbDep,
    hub: HubDep,
) -> RecoveryCodes:
    """Signs the user out everywhere else."""
    if user.totp_secret is not None:
        raise HTTPException(409, "two_factor_on")
    check_password(request, user, body.password)
    step = two_factor.matching_step(body.secret, "".join(body.code.split()))
    if step is None:
        raise HTTPException(422, "wrong_code")
    shown, stored = two_factor.new_recovery_codes()
    user.totp_secret = request.app.state.secret_box.seal({"secret": body.secret})
    user.totp_step, user.recovery_codes = step, stored
    ended = sign_out(db, user, keep=session)
    db.commit()
    for key in ended:
        hub.end_session(key)
    return RecoveryCodes(codes=shown)


@router.post("/recovery-codes")
def renew_codes(body: Confirmed, request: Request, user: UserDep, db: DbDep) -> RecoveryCodes:
    """The old ones stop working."""
    if user.totp_secret is None:
        raise HTTPException(409, "two_factor_off")
    check_password(request, user, body.password)
    shown, user.recovery_codes = two_factor.new_recovery_codes()
    db.commit()
    return RecoveryCodes(codes=shown)


@router.post("/off", status_code=204)
def disable(body: Confirmed, request: Request, user: UserDep, db: DbDep) -> None:
    check_password(request, user, body.password)
    two_factor.switch_off(user)
    db.commit()
