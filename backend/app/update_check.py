"""Weekly look at GitHub for a newer release. Sends nothing about this installation."""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import Engine
from sqlalchemy.orm import Session as DbSession

from .models import Setting, utcnow

log = logging.getLogger(__name__)

REPOSITORY = "JNDMNK/Freie-KNX-Visu-via-docker"
API_URL = f"https://api.github.com/repos/{REPOSITORY}"
LATEST_RELEASE_URL = f"{API_URL}/releases/latest"
# GitHub switches scheduled workflows off after 60 days without activity in the repository.
SCAN_WORKFLOW_URL = f"{API_URL}/actions/workflows/weekly.yml"
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "KNX-Visu"}
INTERVAL = timedelta(days=7)
POLL_SECONDS = 3600
MAX_NOTES_LENGTH = 20_000

CONFIG_KEY = "update_check"
STATE_KEY = "update_state"


def is_enabled(db: DbSession) -> bool:
    row = db.get(Setting, CONFIG_KEY)
    return row is None or bool(row.value.get("enabled", True))


def set_enabled(db: DbSession, enabled: bool) -> None:
    db.merge(Setting(key=CONFIG_KEY, value={"enabled": enabled}))
    db.commit()


def read_state(db: DbSession) -> dict[str, Any]:
    row = db.get(Setting, STATE_KEY)
    return dict(row.value) if row else {}


def parse_version(value: str) -> tuple[int, int, int] | None:
    parts = value.removeprefix("v").split(".")
    if len(parts) != 3 or not all(part.isascii() and part.isdigit() for part in parts):
        return None
    major, minor, patch = (int(part) for part in parts)
    return major, minor, patch


def is_newer(latest: str | None, current: str) -> bool:
    new, old = parse_version(latest or ""), parse_version(current)
    return new is not None and old is not None and new > old


async def check_now(engine: Engine, client: httpx.AsyncClient) -> None:
    with DbSession(engine) as db:
        state = read_state(db)
    state["checked_at"] = utcnow().isoformat()
    state["error"] = None
    try:
        response = await client.get(LATEST_RELEASE_URL, headers=HEADERS, timeout=15)
        if response.status_code != 404:  # 404: nothing released yet
            response.raise_for_status()
            release = response.json()
            if parse_version(str(release["tag_name"])) is None:
                raise ValueError("unexpected release tag")
            state["latest_version"] = str(release["tag_name"]).removeprefix("v")
            state["notes"] = str(release.get("body") or "")[:MAX_NOTES_LENGTH]
        response = await client.get(SCAN_WORKFLOW_URL, headers=HEADERS, timeout=15)
        response.raise_for_status()
        state["scan_active"] = response.json()["state"] == "active"
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        log.warning("Update check failed: %s", type(error).__name__)
        state["error"] = "unreachable"
    with DbSession(engine) as db:
        db.merge(Setting(key=STATE_KEY, value=state))
        db.commit()


def is_due(engine: Engine) -> bool:
    with DbSession(engine) as db:
        if not is_enabled(db):
            return False
        checked_at = read_state(db).get("checked_at")
    return checked_at is None or utcnow() - datetime.fromisoformat(checked_at) >= INTERVAL


async def run_forever(engine: Engine) -> None:
    async with httpx.AsyncClient() as client:
        while True:
            try:
                if is_due(engine):
                    await check_now(engine, client)
            except Exception:
                log.exception("Update check crashed, trying again later")
            await asyncio.sleep(POLL_SECONDS)
