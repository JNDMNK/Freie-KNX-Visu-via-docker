"""Rescue commands for the container console, e.g. `knx-visu reset-password admin`."""

import argparse
import getpass
import sys

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from .config import load_settings
from .db import make_engine, migrate
from .models import Session, User
from .security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, hash_password


def reset_password(username: str) -> int:
    settings = load_settings()
    engine = make_engine(settings.database_path)
    migrate(settings, engine)
    with DbSession(engine) as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            names = ", ".join(db.scalars(select(User.username)))
            print(f"Benutzer nicht gefunden. Vorhanden: {names or 'keine'}", file=sys.stderr)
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


def main() -> int:
    parser = argparse.ArgumentParser(prog="knx-visu")
    commands = parser.add_subparsers(dest="command", required=True)
    reset = commands.add_parser("reset-password", help="Passwort eines Benutzers neu setzen")
    reset.add_argument("username")
    args = parser.parse_args()
    return reset_password(args.username)


if __name__ == "__main__":
    sys.exit(main())
