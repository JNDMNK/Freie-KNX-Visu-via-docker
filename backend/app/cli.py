"""Rescue commands for the container console, e.g. `knx-visu reset-password admin`."""

import argparse
import getpass
import sys

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from . import remote_access, two_factor
from .config import load_settings
from .db import make_engine, migrate
from .models import Session, Setting, User
from .security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, hash_password


def _database() -> DbSession:
    settings = load_settings()
    engine = make_engine(settings.database_path)
    migrate(settings, engine)
    return DbSession(engine)


def _find_user(db: DbSession, username: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        names = ", ".join(db.scalars(select(User.username)))
        print(f"Benutzer nicht gefunden. Vorhanden: {names or 'keine'}", file=sys.stderr)
    return user


def reset_password(username: str) -> int:
    with _database() as db:
        user = _find_user(db, username)
        if user is None:
            return 1
        password = getpass.getpass("Neues Passwort: ")
        if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
            print(f"Mindestens {MIN_PASSWORD_LENGTH} Zeichen verwenden.", file=sys.stderr)
            return 1
        if password != getpass.getpass("Passwort wiederholen: "):
            print("Die Passwörter stimmen nicht überein.", file=sys.stderr)
            return 1
        user.password_hash = hash_password(password)
        db.execute(delete(Session).where(Session.user_id == user.id))
        db.commit()
    print("Passwort geändert. Alle Sitzungen dieses Benutzers wurden beendet.")
    return 0


def reset_two_factor(username: str) -> int:
    with _database() as db:
        user = _find_user(db, username)
        if user is None:
            return 1
        two_factor.switch_off(user)
        db.commit()
    print("Die Zwei-Faktor-Anmeldung dieses Benutzers ist aus.")
    return 0


def reset_access() -> int:
    with _database() as db:
        db.execute(delete(Setting).where(Setting.key == remote_access.KEY))
        db.commit()
    print("Der Zugriff über die Domain ist zurückgesetzt. Bitte den Container neu starten.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="knx-visu")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("reset-password", "Passwort eines Benutzers neu setzen"),
        ("reset-2fa", "Zwei-Faktor-Anmeldung eines Benutzers ausschalten"),
    ):
        commands.add_parser(name, help=text).add_argument("username")
    commands.add_parser("reset-access", help="Domain und Proxy vergessen")
    args = parser.parse_args()
    if args.command == "reset-access":
        return reset_access()
    work = reset_password if args.command == "reset-password" else reset_two_factor
    return work(args.username)


if __name__ == "__main__":
    sys.exit(main())
