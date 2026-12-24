import hashlib
import secrets
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete
from sqlalchemy.orm import Session as DbSession

from .models import Session, User, utcnow

SESSION_LIFETIME = timedelta(days=30)
SESSION_REFRESH_AFTER = timedelta(hours=1)
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 256

_hasher = PasswordHasher()
# Verified for unknown users too, so the response time does not reveal valid names.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(user: User | None, password: str) -> bool:
    try:
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except VerificationError, InvalidHashError:
        return False
    return user is not None


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: DbSession, user: User) -> str:
    now = utcnow()
    db.execute(delete(Session).where(Session.expires_at < now))
    token = secrets.token_urlsafe(32)
    db.add(Session(token_hash=_hash_token(token), user=user, expires_at=now + SESSION_LIFETIME))
    return token


def find_session(db: DbSession, token: str) -> Session | None:
    session = db.get(Session, _hash_token(token))
    now = utcnow()
    if session is None or session.expires_at < now:
        return None
    if now - session.last_seen_at > SESSION_REFRESH_AFTER:
        session.last_seen_at = now
        session.expires_at = now + SESSION_LIFETIME
        db.commit()
    return session


class LoginLimiter:
    """Counts failed logins in memory; a restart clears it."""

    MAX_KEYS = 10_000

    def __init__(
        self,
        max_failures: int = 5,
        window_seconds: float = 900,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max = max_failures
        self._window = window_seconds
        self._clock = clock
        self._failures: OrderedDict[str, list[float]] = OrderedDict()

    def _recent(self, key: str) -> list[float]:
        cutoff = self._clock() - self._window
        return [moment for moment in self._failures.get(key, []) if moment > cutoff]

    def retry_after(self, key: str) -> int:
        """Seconds until the next attempt is allowed, 0 if allowed now."""
        recent = self._recent(key)
        if len(recent) < self._max:
            return 0
        return max(1, int(recent[-self._max] + self._window - self._clock()) + 1)

    def record_failure(self, key: str) -> None:
        self._failures[key] = [*self._recent(key), self._clock()][-self._max :]
        self._failures.move_to_end(key)
        while len(self._failures) > self.MAX_KEYS:
            self._failures.popitem(last=False)

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)
