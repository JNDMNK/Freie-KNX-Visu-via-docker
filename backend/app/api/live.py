"""WebSocket /api/live: values to the browser, commands from the browser."""

import asyncio
import contextlib
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session as DbSession

from .. import activity
from ..access import Access, access_for
from ..deps import cookie_name
from ..live import LiveHub, Subscription, WriteRefused
from ..network import identify_client, is_same_origin
from ..security import find_session

router = APIRouter()

HEARTBEAT_SECONDS = 15.0
MAX_MESSAGE = 4096
# Codes for the browser: 4401 = sign in again, 1008 = refused.
SIGNED_OUT = 4401
POLICY = 1008


def _check_session(
    socket: WebSocket, datapoint_id: int | None = None
) -> tuple[str, Access, str] | None:
    token = socket.cookies.get(cookie_name(identify_client(socket, socket.app.state.settings)))
    if not token:
        return None
    with DbSession(socket.app.state.engine) as db:
        session = find_session(db, token)
        if session is None:
            return None
        return session.token_hash, access_for(db, session.user, datapoint_id), session.user.username


class _Connection:
    def __init__(
        self, socket: WebSocket, hub: LiveHub, subscription: Subscription, username: str
    ) -> None:
        self.socket = socket
        self.hub = hub
        self.subscription = subscription
        self.sending = asyncio.Lock()
        self.username = username

    async def send(self, message: dict[str, object]) -> None:
        async with self.sending:
            await self.socket.send_json(message)

    def recheck(self) -> bool:
        """Rights can end while the connection is open. Returns False when signed out."""
        found = _check_session(self.socket)
        if found is None:
            self.subscription.ended.set()
            return False
        self.subscription.set_access(found[1])
        self.username = found[2]
        return True

    def access_now(self, datapoint_id: int) -> Access | None:
        """The rights for one command, always from the database. None when signed out."""
        # Ids start at 1. Whatever the browser made up must not reach the database.
        known = self.hub.look(datapoint_id) is not None
        found = _check_session(self.socket, datapoint_id if known else 0)
        if found is None:
            self.subscription.ended.set()
            return None
        self.username = found[2]
        return found[1]

    async def push(self) -> None:
        while True:
            await self.subscription.wake.wait()
            if self.subscription.recheck:
                self.subscription.recheck = False
                if not self.recheck():
                    return
            for message in self.hub.take_messages(self.subscription):
                await self.send(message)

    async def heartbeat(self) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            if self.recheck():
                await self.send({"type": "ping"})

    async def receive(self) -> None:
        while True:
            text = await self.socket.receive_text()
            try:
                message = json.loads(text) if len(text) <= MAX_MESSAGE else None
            except ValueError, RecursionError:
                message = None
            if not isinstance(message, dict) or message.get("type") != "write":
                await self.socket.close(POLICY)
                return
            command, datapoint = message.get("id"), message.get("datapoint")
            if type(command) is not int or type(datapoint) is not int:
                await self.socket.close(POLICY)
                return
            access = self.access_now(datapoint)
            if access is None:
                return
            error = None
            try:
                await self.hub.write(access, datapoint, message.get("value"))
            except WriteRefused as refused:
                error = str(refused)
            activity.record(
                self.socket.app.state.engine,
                self.hub,
                self.username,
                datapoint,
                message.get("value"),
                error,
            )
            await self.send({"type": "result", "id": command, "error": error})


@router.websocket("/live")
async def live(socket: WebSocket) -> None:
    # Browsers let any website open a WebSocket with our cookies, so the origin decides.
    if not is_same_origin(socket):
        await socket.close(POLICY)
        return
    found = _check_session(socket)
    await socket.accept()
    if found is None:
        await socket.close(SIGNED_OUT)
        return

    hub: LiveHub = socket.app.state.live
    session_key, access, username = found
    subscription = hub.subscribe(access, session_key)
    connection = _Connection(socket, hub, subscription, username)
    ended = asyncio.create_task(subscription.ended.wait())
    tasks: list[asyncio.Task[None]] = [
        asyncio.create_task(work)
        for work in (connection.push(), connection.heartbeat(), connection.receive())
    ]
    try:
        await asyncio.wait([ended, *tasks], return_when=asyncio.FIRST_COMPLETED)
    finally:
        hub.unsubscribe(subscription)
        for task in (ended, *tasks):
            task.cancel()
        # Not gather(): it hides who cancelled us, and anyio needs to know.
        await asyncio.wait([ended, *tasks])
    if subscription.ended.is_set():
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await socket.close(SIGNED_OUT)
    for task in tasks:
        error = None if task.cancelled() else task.exception()
        if error and not isinstance(error, WebSocketDisconnect):
            raise error
