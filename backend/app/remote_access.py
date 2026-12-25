"""Reaching the app through a reverse proxy: which one is trusted, and whether it works.

Only what the admin confirmed is trusted. Direct access from the local network never depends on
these settings, so a mistake locks nobody out.
"""

import asyncio
import ipaddress
import logging
import re
import secrets
import socket
import ssl
import time
from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, Any

import httpx
from fastapi import FastAPI
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy.orm import Session as DbSession
from starlette.requests import HTTPConnection
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .config import IPNetwork
from .models import Setting, utcnow
from .network import LOCAL_NETWORKS, parse_address

log = logging.getLogger(__name__)

KEY = "remote_access"
MAX_SEEN = 5
PROBE_SECONDS = 60.0
TIMEOUT_SECONDS = 10.0
LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
DOMAIN = re.compile(rf"{LABEL}(\.{LABEL})+")


def _check_domain(value: str) -> str:
    value = value.strip().lower().removeprefix("https://").removesuffix("/").removesuffix(".")
    try:
        value = value.encode("idna").decode()
    except UnicodeError:
        raise ValueError("not a domain") from None
    if len(value) > 253 or not DOMAIN.fullmatch(value) or parse_address(value):
        raise ValueError("not a domain")
    return value


def _check_proxy(value: str) -> str:
    address = parse_address(value)
    if address is None or not any(address in network for network in LOCAL_NETWORKS):
        raise ValueError("not an address of a local network")
    return str(address)


class RemoteAccess(BaseModel):
    domain: Annotated[str, AfterValidator(_check_domain)] | None = None
    proxies: list[Annotated[str, AfterValidator(_check_proxy)]] = Field(default=[], max_length=5)
    # Admins sign in through the proxy only with a second step.
    admins_need_code: bool = True


def read(db: DbSession) -> RemoteAccess:
    row = db.get(Setting, KEY)
    return RemoteAccess.model_validate(row.value) if row else RemoteAccess()


def save(db: DbSession, access: RemoteAccess) -> None:
    db.merge(Setting(key=KEY, value=access.model_dump()))
    db.commit()


def apply(app: FastAPI, access: RemoteAccess) -> None:
    """Counts from the next request on. Proxies from the environment stay trusted."""
    chosen: tuple[IPNetwork, ...] = tuple(ipaddress.ip_network(ip) for ip in access.proxies)
    app.state.settings = replace(
        app.state.settings, trusted_proxies=(*app.state.fixed_proxies, *chosen)
    )


class SeenProxies:
    """Which unknown proxies forwarded something lately, so nobody has to look up an address."""

    def __init__(self) -> None:
        self._seen: dict[str, dict[str, Any]] = {}

    def note(self, connection: HTTPConnection) -> None:
        address = parse_address(connection.client.host) if connection.client else None
        if address is None or not any(address in network for network in LOCAL_NETWORKS):
            return
        ip = str(address)
        self._seen.pop(ip, None)
        self._seen[ip] = {"ip": ip, "host": connection.url.hostname or "", "at": utcnow()}
        while len(self._seen) > MAX_SEEN:
            del self._seen[next(iter(self._seen))]

    def recent(self) -> list[dict[str, Any]]:
        return list(reversed(self._seen.values()))


class Probes:
    """Keys that one connection test puts into the addresses it calls."""

    def __init__(self) -> None:
        self._until: dict[str, float] = {}

    def add(self) -> str:
        now = time.monotonic()
        self._until = {key: until for key, until in self._until.items() if until > now}
        key = secrets.token_urlsafe(16)
        self._until[key] = now + PROBE_SECONDS
        return key

    def knows(self, key: str) -> bool:
        return self._until.get(key, 0) > time.monotonic()


class Check(BaseModel):
    """`name` and `result` are keys of the texts in the app."""

    name: str
    ok: bool
    result: str
    detail: str | None = None


def _certificate(domain: str) -> Check:
    context = ssl.create_default_context()
    try:
        with (
            socket.create_connection((domain, 443), TIMEOUT_SECONDS) as plain,
            context.wrap_socket(plain, server_hostname=domain) as secure,
        ):
            certificate = secure.getpeercert() or {}
    except ssl.SSLCertVerificationError as error:
        return Check(name="certificate", ok=False, result="invalid", detail=error.verify_message)
    except OSError:
        return Check(name="certificate", ok=False, result="unreachable")
    ends = datetime.fromtimestamp(ssl.cert_time_to_seconds(str(certificate["notAfter"])), UTC)
    return Check(name="certificate", ok=True, result="valid", detail=ends.date().isoformat())


async def run_checks(domain: str, probes: Probes) -> list[Check]:
    """Calls the app through its own domain. Stops where the rest cannot work."""
    try:
        found = await asyncio.get_running_loop().getaddrinfo(domain, 443, type=socket.SOCK_STREAM)
    except OSError:
        return [Check(name="domain", ok=False, result="unknown")]
    addresses = ", ".join(dict.fromkeys(str(entry[4][0]) for entry in found))
    checks = [Check(name="domain", ok=True, result="found", detail=addresses)]

    checks.append(await asyncio.to_thread(_certificate, domain))
    if not checks[-1].ok:
        return checks

    key = probes.add()
    # The proxy settings of the environment are for the internet, not for the own house.
    trust = ssl.create_default_context()  # the same certificates as in the check above
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, trust_env=False, verify=trust) as client:
        try:
            response = await client.get(f"https://{domain}/api/probe/{key}")
            answer = response.json() if response.status_code == 200 else {}
        except httpx.HTTPError, ValueError:
            answer = {}
        if not isinstance(answer, dict) or answer.get("probe") != key:
            checks.append(Check(name="app", ok=False, result="other"))
            return checks
        checks.append(Check(name="app", ok=True, result="reached"))
        checks.append(_client_check(answer))
        checks.append(await _socket_check(domain, key))
        try:
            closed = (await client.get(f"https://{domain}/panel/test")).status_code != 200
        except httpx.HTTPError:
            closed = True
        checks.append(Check(name="panel", ok=closed, result="closed" if closed else "open"))
    return checks


def _client_check(answer: dict[str, Any]) -> Check:
    proxy, ip = str(answer.get("proxy")), str(answer.get("ip"))
    if not answer.get("via_proxy"):
        return Check(name="client", ok=False, result="no_headers", detail=proxy)
    if not answer.get("trusted"):
        return Check(name="client", ok=False, result="untrusted", detail=proxy)
    if not answer.get("https"):
        return Check(name="client", ok=False, result="no_https")
    if ip == proxy:
        return Check(name="client", ok=False, result="no_address", detail=proxy)
    return Check(name="client", ok=True, result="known", detail=ip)


async def _socket_check(domain: str, key: str) -> Check:
    try:
        async with connect(
            f"wss://{domain}/api/probe/{key}", open_timeout=TIMEOUT_SECONDS, proxy=None
        ) as connection:
            async with asyncio.timeout(TIMEOUT_SECONDS):
                ok = await connection.recv() == key
    except (OSError, WebSocketException, TimeoutError) as error:
        log.info("The WebSocket test through %s failed: %s", domain, type(error).__name__)
        ok = False
    return Check(name="websocket", ok=ok, result="works" if ok else "blocked")
