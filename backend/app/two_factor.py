"""The second step of signing in: a code from an app, or one of the recovery codes."""

import base64
import hashlib
import io
import secrets
import time

import segno
from cryptography.hazmat.primitives.hashes import SHA1
from cryptography.hazmat.primitives.twofactor import InvalidToken
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from sqlalchemy import CursorResult, update
from sqlalchemy.orm import Session as DbSession

from .models import User
from .secret_box import SecretBox, SecretsUnreadable

STEP_SECONDS = 30
DIGITS = 6
SECRET_BYTES = 20
RECOVERY_CODES = 10
ISSUER = "KNX-Visu"


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode()


def _totp(secret: str) -> TOTP:
    # The apps know nothing but SHA-1, and it is not weak in this use.
    return TOTP(base64.b32decode(secret), DIGITS, SHA1(), STEP_SECONDS)  # noqa: S303


def picture(secret: str, username: str) -> str:
    """The QR code for the app, as an address that an <img> can show."""
    out = io.BytesIO()
    uri = _totp(secret).get_provisioning_uri(username, ISSUER)
    segno.make(uri, error="m", micro=False).save(out, kind="svg", scale=6, border=4, light="white")
    return "data:image/svg+xml;base64," + base64.b64encode(out.getvalue()).decode()


def matching_step(secret: str, code: str, now: float | None = None) -> int | None:
    """Which half minute the code belongs to. The clocks may differ by one."""
    if len(code) != DIGITS or not code.isascii() or not code.isdigit():
        return None
    current = int((time.time() if now is None else now) // STEP_SECONDS)
    for step in (current, current - 1, current + 1):
        try:
            _totp(secret).verify(code.encode(), step * STEP_SECONDS)
        except InvalidToken:
            continue
        return step
    return None


def _hash(code: str) -> str:
    # 80 random bits need no slow hash.
    return hashlib.sha256(code.encode()).hexdigest()


def new_recovery_codes() -> tuple[list[str], list[str]]:
    """The codes to show once, and what is stored of them."""
    codes = [
        base64.b32encode(secrets.token_bytes(10)).decode().lower() for _ in range(RECOVERY_CODES)
    ]
    shown = ["-".join(code[i : i + 4] for i in range(0, 16, 4)) for code in codes]
    return shown, [_hash(code) for code in codes]


def use_code(db: DbSession, box: SecretBox, user: User, code: str) -> bool:
    """Every code works once, also when two requests bring it at the same moment."""
    code = "".join(code.split()).replace("-", "").lower()
    if user.totp_secret is None:
        return False
    try:
        step = matching_step(box.open(user.totp_secret)["secret"], code)
    except SecretsUnreadable:
        step = None  # the key was lost, the recovery codes still work
    if step is not None:
        change = (
            update(User).where(User.id == user.id, User.totp_step < step).values(totp_step=step)
        )
    elif _hash(code) in user.recovery_codes:
        left = [known for known in user.recovery_codes if known != _hash(code)]
        change = (
            update(User)
            .where(User.id == user.id, User.recovery_codes == user.recovery_codes)
            .values(recovery_codes=left)
        )
    else:
        return False
    result = db.execute(change, execution_options={"synchronize_session": False})
    db.refresh(user)
    assert isinstance(result, CursorResult)  # noqa: S101
    return result.rowcount == 1


def switch_off(user: User) -> None:
    user.totp_secret, user.totp_step, user.recovery_codes = None, 0, []
