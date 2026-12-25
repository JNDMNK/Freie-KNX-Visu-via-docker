"""Shared request dependencies. Every protected route goes through one of these."""

from collections.abc import AsyncIterator, Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session as DbSession

from .config import Settings
from .live import LiveHub
from .models import Session, User
from .network import Client, identify_client
from .security import find_session

# Two names, so the HTTPS cookie is never sent or overwritten over plain HTTP.
SECURE_COOKIE = "__Host-knxvisu"
LOCAL_COOKIE = "knxvisu_local"


def cookie_name(client: Client) -> str:
    return SECURE_COOKIE if client.is_https else LOCAL_COOKIE


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_db(request: Request) -> Iterator[DbSession]:
    with DbSession(request.app.state.engine) as db:
        yield db


def get_hub(request: Request) -> LiveHub:
    hub: LiveHub = request.app.state.live
    return hub


HubDep = Annotated[LiveHub, Depends(get_hub)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
DbDep = Annotated[DbSession, Depends(get_db)]


def get_client(request: Request, settings: SettingsDep) -> Client:
    return identify_client(request, settings)


ClientDep = Annotated[Client, Depends(get_client)]


def get_optional_session(request: Request, client: ClientDep, db: DbDep) -> Session | None:
    token = request.cookies.get(cookie_name(client))
    return find_session(db, token) if token else None


OptionalSessionDep = Annotated[Session | None, Depends(get_optional_session)]


def get_user(session: OptionalSessionDep) -> User:
    if session is None:
        raise HTTPException(401, "not_authenticated")
    return session.user


def get_admin(user: Annotated[User, Depends(get_user)]) -> User:
    if user.role != "admin":
        raise HTTPException(403, "admin_required")
    return user


async def announce_change(request: Request, hub: HubDep) -> AsyncIterator[None]:
    """For routers that change rooms, devices, views or rights. Failed requests raise past this."""
    yield
    if request.method != "GET" and not request.url.path.endswith("/draft"):
        hub.structure_changed()


def require_local(client: ClientDep) -> None:
    if not client.is_local:
        raise HTTPException(403, "local_network_only")
