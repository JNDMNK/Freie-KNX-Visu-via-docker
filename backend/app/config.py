"""Process settings. Everything a user configures lives in the database, not here."""

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

type IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def _find_version() -> str:
    """version.txt is the single source of the version number."""
    return (REPO_ROOT / "version.txt").read_text(encoding="utf-8").strip()


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    static_dir: Path
    version: str = field(default_factory=_find_version)
    trusted_proxies: tuple[IPNetwork, ...] = ()
    update_check_loop: bool = True
    secret_key: str | None = field(default=None, repr=False)

    @property
    def database_path(self) -> Path:
        return self.data_dir / "knx-visu.db"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"


def load_settings() -> Settings:
    proxies = os.environ.get("KNXVISU_TRUSTED_PROXIES", "")
    return Settings(
        data_dir=Path(os.environ.get("KNXVISU_DATA_DIR", "/data")),
        static_dir=Path(os.environ.get("KNXVISU_STATIC_DIR", REPO_ROOT / "frontend" / "dist")),
        trusted_proxies=tuple(
            ipaddress.ip_network(part.strip(), strict=False)
            for part in proxies.split(",")
            if part.strip()
        ),
        secret_key=os.environ.get("KNXVISU_SECRET_KEY") or None,
    )
