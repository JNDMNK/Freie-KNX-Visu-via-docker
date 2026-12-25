"""Taking everything along in one encrypted file, and bringing it back.

The file holds the database and the key that opens the credentials in it, so it is always
encrypted with a password. The copies in /data/backups hold only the database.
"""

import json
import os
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from alembic.script import ScriptDirectory
from alembic.util import CommandError
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as DbSession

from .config import Settings
from .db import alembic_config, backup_database, make_engine, upgrade
from .models import DriverInstance, Session, User, utcnow
from .secret_box import SecretBox, SecretsUnreadable

MAGIC = b"KNXVISU1"
SALT, NONCE, LENGTH = 16, 12, 4
SQLITE = b"SQLite format 3\0"
RESTORE_BACKUPS_KEPT = 5
MIN_FILE_PASSWORD = 8


class BackupInvalid(Exception):
    """The text is an error code for the browser."""


def _cipher(password: str, salt: bytes) -> AESGCM:
    return AESGCM(Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode()))


def create(settings: Settings, box: SecretBox, password: str) -> bytes:
    """The whole installation. Nobody stays signed in through it."""
    copy = settings.data_dir / f"export-{secrets.token_hex(8)}.db"
    try:
        backup_database(settings.database_path, copy)
        with closing(sqlite3.connect(copy)) as raw:
            raw.execute("DELETE FROM session")
            raw.commit()
            raw.execute("PRAGMA journal_mode=DELETE")
            raw.execute("VACUUM")
        database = copy.read_bytes()
    finally:
        _remove(copy)
    about = {"key": box.key, "version": settings.version, "created_at": utcnow().isoformat()}
    header = json.dumps(about).encode()
    content = len(header).to_bytes(LENGTH) + header + database
    salt, nonce = os.urandom(SALT), os.urandom(NONCE)
    return MAGIC + salt + nonce + _cipher(password, salt).encrypt(nonce, content, MAGIC)


def unpack(file: bytes, password: str) -> tuple[bytes, SecretBox]:
    """The database and the key of a downloaded file."""
    start = len(MAGIC)
    if not file.startswith(MAGIC) or len(file) < start + SALT + NONCE + 16:
        raise BackupInvalid("backup_invalid")
    salt, nonce = file[start : start + SALT], file[start + SALT : start + SALT + NONCE]
    try:
        content = _cipher(password, salt).decrypt(nonce, file[start + SALT + NONCE :], MAGIC)
    except InvalidTag:
        raise BackupInvalid("backup_password_wrong") from None
    end = LENGTH + int.from_bytes(content[:LENGTH])
    try:
        return content[end:], SecretBox(str(json.loads(content[LENGTH:end])["key"]))
    except ValueError, KeyError, TypeError:
        raise BackupInvalid("backup_invalid") from None


def restore(settings: Settings, box: SecretBox, database: bytes, old_box: SecretBox) -> None:
    """Checks everything on a copy first. The data of now is kept as a backup.

    Drivers must not run meanwhile, and everybody has to sign in again afterwards.
    """
    copy = settings.data_dir / f"restore-{secrets.token_hex(8)}.db"
    try:
        copy.write_bytes(database)
        _prepare(copy, box, old_box)
        _keep_current(settings)
        with (
            closing(sqlite3.connect(copy)) as source,
            closing(sqlite3.connect(settings.database_path, timeout=10)) as target,
        ):
            source.backup(target)
    finally:
        _remove(copy)


def _prepare(copy: Path, box: SecretBox, old_box: SecretBox) -> None:
    if not copy.read_bytes().startswith(SQLITE):
        raise BackupInvalid("backup_invalid")
    try:
        with closing(sqlite3.connect(copy)) as raw:
            healthy = raw.execute("PRAGMA quick_check").fetchone() == ("ok",)
            (revision,) = raw.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.DatabaseError, TypeError:
        raise BackupInvalid("backup_invalid") from None
    if not healthy:
        raise BackupInvalid("backup_invalid")
    try:
        ScriptDirectory.from_config(alembic_config()).get_revision(revision)
    except CommandError:
        raise BackupInvalid("backup_newer") from None

    engine = make_engine(copy)
    try:
        upgrade(engine)
        with DbSession(engine) as db:
            if not db.scalar(select(func.count()).where(User.role == "admin")):
                raise BackupInvalid("backup_invalid")
            db.execute(delete(Session))
            if box.key != old_box.key:
                _change_key(db, box, old_box)
            db.commit()
    finally:
        engine.dispose()
    with closing(sqlite3.connect(copy)) as raw:
        raw.execute("PRAGMA journal_mode=DELETE")  # nothing left in a second file


def _change_key(db: DbSession, box: SecretBox, old_box: SecretBox) -> None:
    try:
        for user in db.scalars(select(User).where(User.totp_secret.is_not(None))):
            user.totp_secret = box.seal(old_box.open(user.totp_secret))
        for instance in db.scalars(
            select(DriverInstance).where(DriverInstance.secrets.is_not(None))
        ):
            instance.secrets = box.seal(old_box.open(instance.secrets))
    except SecretsUnreadable:
        raise BackupInvalid("backup_invalid") from None


def _keep_current(settings: Settings) -> None:
    with closing(sqlite3.connect(settings.database_path)) as raw:
        if raw.execute('SELECT count(*) FROM "user"').fetchone() == (0,):
            return  # a new installation
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    backup_database(settings.database_path, settings.backup_dir / f"before-restore-{stamp}.db")
    for old in sorted(settings.backup_dir.glob("before-restore-*.db"))[:-RESTORE_BACKUPS_KEPT]:
        old.unlink()


def _remove(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)


@dataclass(frozen=True)
class StoredBackup:
    name: str
    reason: str  # migration or restore
    created_at: datetime
    size: int


def stored(settings: Settings) -> list[StoredBackup]:
    """What the app kept by itself, the newest first."""
    found = []
    for path in settings.backup_dir.glob("before-*.db"):
        reason, stamp = path.stem.split("-")[1:3]
        try:
            at = datetime.strptime(stamp, "%Y%m%dT%H%M%S%fZ").replace(tzinfo=UTC)
        except ValueError:
            continue
        found.append(StoredBackup(path.name, reason, at, path.stat().st_size))
    return sorted(found, key=lambda item: item.created_at, reverse=True)


def read_stored(settings: Settings, name: str) -> bytes:
    if all(item.name != name for item in stored(settings)):
        raise BackupInvalid("backup_missing")
    return (settings.backup_dir / name).read_bytes()
