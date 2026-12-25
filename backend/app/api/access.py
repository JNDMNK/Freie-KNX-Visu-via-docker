"""Setting up and testing the way through a reverse proxy."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket
from pydantic import BaseModel

from .. import remote_access
from ..deps import ClientDep, DbDep, SettingsDep, get_admin
from ..network import is_trusted

router = APIRouter()
admin = APIRouter(prefix="/admin/access", dependencies=[Depends(get_admin)])


class Seen(BaseModel):
    ip: str
    host: str
    at: datetime


class Connection(BaseModel):
    """How this very request came in."""

    ip: str
    https: bool
    via_proxy: bool
    trusted: bool


class AccessState(BaseModel):
    settings: remote_access.RemoteAccess
    fixed_proxies: list[str]
    seen: list[Seen]
    connection: Connection


def _connection(request: Request, client: ClientDep, settings: SettingsDep) -> Connection:
    peer = request.client.host if request.client else ""
    return Connection(
        ip=client.ip,
        https=client.is_https,
        via_proxy=client.via_proxy,
        trusted=is_trusted(peer, settings),
    )


def _state(request: Request, db: DbDep, client: ClientDep, settings: SettingsDep) -> AccessState:
    return AccessState(
        settings=remote_access.read(db),
        fixed_proxies=[str(network) for network in request.app.state.fixed_proxies],
        seen=[
            Seen.model_validate(entry)
            for entry in request.app.state.seen_proxies.recent()
            if not is_trusted(entry["ip"], settings)
        ],
        connection=_connection(request, client, settings),
    )


@admin.get("")
def read_access(
    request: Request, db: DbDep, client: ClientDep, settings: SettingsDep
) -> AccessState:
    return _state(request, db, client, settings)


@admin.put("")
async def save_access(
    body: remote_access.RemoteAccess, request: Request, db: DbDep
) -> remote_access.RemoteAccess:
    remote_access.save(db, body)
    remote_access.apply(request.app, body)
    return body


@admin.post("/test")
async def run_test(request: Request, db: DbDep) -> list[remote_access.Check]:
    domain = remote_access.read(db).domain
    if domain is None:
        raise HTTPException(409, "domain_missing")
    return await remote_access.run_checks(domain, request.app.state.probes)


router.include_router(admin)


@router.get("/probe/{key}")
def probe(
    key: str, request: Request, client: ClientDep, settings: SettingsDep
) -> dict[str, object]:
    """Answers the connection test, which knows the key, and nobody else."""
    if not request.app.state.probes.knows(key):
        raise HTTPException(404, "not_found")
    connection = _connection(request, client, settings).model_dump()
    return {"probe": key, "proxy": request.client.host if request.client else "", **connection}


@router.websocket("/probe/{key}")
async def probe_socket(socket: WebSocket, key: str) -> None:
    if not socket.app.state.probes.knows(key):
        await socket.close(1008)
        return
    await socket.accept()
    await socket.send_text(key)
    await socket.close()
