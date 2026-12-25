"""Encrypts access data before it goes into the database."""

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from .config import Settings

MIN_KEY_LENGTH = 32


class SecretsUnreadable(Exception):
    """The key does not match, for example after restoring only the database."""


class SecretBox:
    def __init__(self, key: str) -> None:
        self.key = key  # goes nowhere but into an encrypted backup
        self._fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))

    def seal(self, secrets: dict[str, Any]) -> str:
        return self._fernet.encrypt(json.dumps(secrets).encode()).decode()

    def open(self, sealed: str | None) -> dict[str, Any]:
        if sealed is None:
            return {}
        try:
            content: dict[str, Any] = json.loads(self._fernet.decrypt(sealed.encode()))
        except InvalidToken:
            raise SecretsUnreadable from None
        return content


def load_secret_box(settings: Settings) -> SecretBox:
    """Use KNXVISU_SECRET_KEY, or a key file that is created on the first start."""
    if settings.secret_key:
        if len(settings.secret_key) < MIN_KEY_LENGTH:
            raise ValueError(f"KNXVISU_SECRET_KEY needs at least {MIN_KEY_LENGTH} characters")
        return SecretBox(settings.secret_key)
    path = settings.data_dir / "secret.key"
    if not path.exists():
        # Written in full before it gets its name: half a key would lose all secrets.
        partial = path.with_suffix(".partial")
        partial.unlink(missing_ok=True)
        descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as file:
            file.write(Fernet.generate_key().decode())
            file.flush()
            os.fsync(file.fileno())
        partial.replace(path)
    return SecretBox(path.read_text().strip())
