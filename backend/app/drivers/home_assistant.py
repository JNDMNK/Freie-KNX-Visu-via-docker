"""Devices from Home Assistant, through its WebSocket API.

https://developers.home-assistant.io/docs/api/websocket
"""

import asyncio
import contextlib
import json
import logging
import socket
import ssl
import struct
from collections.abc import AsyncGenerator, Callable, Iterable
from typing import Any

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import (
    ConnectionClosed,
    InvalidHandshake,
    InvalidMessage,
    InvalidStatus,
    WebSocketException,
)

from .base import DatapointSpec, Driver, DriverError, DriverSink, DriverState, Value
from .home_assistant_codec import UNAVAILABLE, Json, State, command, read

log = logging.getLogger(__name__)
# The library writes whole messages, and with them the token.
_quiet = logging.getLogger("app.home_assistant.library")
_quiet.setLevel(logging.CRITICAL)

TIMEOUT = 8.0
LIST_TIMEOUT = 20.0
WRITE_TIMEOUT = 3.0
PING_SECONDS = 10
# The states of a big installation come in one message.
MAX_MESSAGE = 64 * 1024 * 1024
RETRY_SECONDS = (3, 5, 10, 30)
# Home Assistant reports every wrong login to its owner and may block the address.
RETRY_WRONG_TOKEN = 600


class _Connect(connect):
    def process_redirect(self, exc: Exception) -> Exception | str:
        """The token goes only to the address that the admin typed."""
        return exc


def explain(error: BaseException) -> str:
    """An error code the interface has a helpful text for."""
    match error:
        case DriverError():
            return str(error)
        case InvalidStatus(response=response) if response.status_code == 403:
            return "ha_refused"
        case ssl.SSLError():
            return "ha_tls"
        case InvalidMessage() | InvalidHandshake() | ValueError() | KeyError():
            return "ha_other_server"
        case TimeoutError():
            return "ha_no_answer"
        case ConnectionClosed():
            return "ha_connection_lost"
    return "ha_unreachable"


class HomeAssistant:
    """One connection that is signed in."""

    def __init__(self, socket: ClientConnection) -> None:
        self._socket = socket
        self._last_id = 0
        self._waiting: dict[int, tuple[asyncio.Future[Any], Callable[[Any], None] | None]] = {}
        self.on_event: Callable[[Json], None] = lambda event: None

    async def listen(self) -> None:
        """Runs until the connection ends, then raises."""
        try:
            while True:
                message = json.loads(await self._socket.recv())
                kind = message.get("type")
                if kind == "event":
                    self.on_event(message["event"])
                elif kind in ("result", "pong") and message["id"] in self._waiting:
                    future, handle = self._waiting.pop(message["id"])
                    if future.done():
                        continue
                    if kind == "result" and not message.get("success"):
                        log.warning("Home Assistant refused %s", message.get("error"))
                        future.set_exception(DriverError("ha_refused"))
                    else:
                        if handle:
                            handle(message.get("result"))
                        future.set_result(message.get("result"))
        finally:
            for future, _ in self._waiting.values():
                if not future.done():
                    future.set_exception(DriverError("ha_connection_lost"))

    async def _send(
        self, kind: str, handle: Callable[[Any], None] | None = None, **fields: Any
    ) -> asyncio.Future[Any]:
        self._last_id += 1
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        # An answer that nobody waits for any more is no problem.
        future.add_done_callback(lambda done: done.cancelled() or done.exception())
        self._waiting[self._last_id] = future, handle
        await self._socket.send(json.dumps({"id": self._last_id, "type": kind, **fields}))
        return future

    async def ask(
        self, kind: str, handle: Callable[[Any], None] | None = None, **fields: Any
    ) -> Any:
        """`handle` gets the answer before any message that arrives after it."""
        return await asyncio.wait_for(await self._send(kind, handle, **fields), LIST_TIMEOUT)

    async def call(self, service: str, entity: str, data: Json) -> None:
        """Raises when Home Assistant refuses or does not get the command.

        The answer comes when the device has finished, which can take long. An answered ping
        shows as well that the command arrived. Without both, the connection is thrown away
        with everything that is still on its way.
        """
        try:
            async with asyncio.timeout(WRITE_TIMEOUT):
                answer = await self._send(
                    "call_service",
                    domain=entity.partition(".")[0],
                    service=service,
                    service_data=data,
                    target={"entity_id": entity},
                )
                pong = await self._send("ping")
                await asyncio.wait({answer}, timeout=WRITE_TIMEOUT * 0.9)
                if not answer.done():
                    await pong
                    return
                await answer
        except TimeoutError:
            self._abort()
            raise

    def _abort(self) -> None:
        transport = self._socket.transport
        with contextlib.suppress(OSError):
            transport.get_extra_info("socket").setsockopt(
                socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0)
            )
        transport.abort()


@contextlib.asynccontextmanager
async def open_connection(config: Json) -> AsyncGenerator[HomeAssistant]:
    """Connects and signs in. Somebody has to run `listen` for answers."""
    if "secret_error" in config:
        raise DriverError(config["secret_error"])
    host = f"[{config['host']}]" if ":" in config["host"] else config["host"]
    secure = config["tls"]
    tls = await asyncio.to_thread(ssl.create_default_context) if secure else None
    async with _Connect(
        f"{'wss' if secure else 'ws'}://{host}:{config['port']}/api/websocket",
        ssl=tls,
        proxy=None,
        open_timeout=TIMEOUT,
        close_timeout=1,
        ping_interval=PING_SECONDS,
        ping_timeout=PING_SECONDS / 2,
        max_size=MAX_MESSAGE,
        logger=_quiet,
        user_agent_header=None,
    ) as connection:
        async with asyncio.timeout(TIMEOUT):
            hello = json.loads(await connection.recv())
            if hello["type"] != "auth_required":
                raise DriverError("ha_other_server")
            await connection.send(
                json.dumps({"type": "auth", "access_token": config.get("token", "")})
            )
            if json.loads(await connection.recv())["type"] != "auth_ok":
                raise DriverError("ha_token")
        yield HomeAssistant(connection)


async def ask_once(config: Json, kinds: Iterable[str]) -> list[Any]:
    """Connects only for these questions. Raises DriverError."""
    try:
        async with open_connection(config) as home:
            listening = asyncio.create_task(home.listen())
            try:
                return [await home.ask(kind) for kind in kinds]
            finally:
                listening.cancel()
                await asyncio.gather(listening, return_exceptions=True)
    except (WebSocketException, OSError, TimeoutError, ValueError, KeyError) as error:
        raise DriverError(explain(error)) from error


class HomeAssistantDriver(Driver):
    def __init__(
        self, config: dict[str, Any], sink: DriverSink, points: Iterable[DatapointSpec] = ()
    ) -> None:
        super().__init__(config, sink, points)
        self._home: HomeAssistant | None = None
        self._task: asyncio.Task[None] | None = None
        # What Home Assistant said last about each entity, in this connection.
        self._states: dict[str, State] = {}

    def set_points(self, points: Iterable[DatapointSpec]) -> None:
        super().set_points(points)
        self._by_entity: dict[str, list[DatapointSpec]] = {}
        for point in self.points.values():
            self._by_entity.setdefault(point.options["entity"], []).append(point)

    async def start(self) -> None:
        self.sink.state_changed(DriverState.CONNECTING)
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def list_datapoints(self) -> list[DatapointSpec]:
        return []  # the admin chooses them from the list of devices

    async def read(self, address: str) -> None:
        """All states are here already, as Home Assistant sends every change."""
        if self._home is None:
            raise DriverError("not_connected")
        if point := self.points.get(address):
            self._report(point)

    async def write(self, address: str, value: Value) -> None:
        home, point = self._home, self.points.get(address)
        if home is None or point is None:
            raise DriverError("not_connected")
        entity = point.options["entity"]
        # Home Assistant itself does not complain about these.
        if self._states.get(entity, {"state": UNAVAILABLE})["state"] == UNAVAILABLE:
            raise DriverError("device_offline")
        try:
            await home.call(*_order(point, value))
        except TimeoutError as error:
            raise DriverError("write_unclear") from error
        except (DriverError, WebSocketException, OSError, ValueError) as error:
            raise DriverError("write_failed") from error

    async def _run(self) -> None:
        attempt = 0
        while True:
            error = "ha_failed"
            try:
                await self._session()
            except* (DriverError, WebSocketException, OSError, TimeoutError) as problems:
                error = "ha_connection_lost" if self._home else explain(problems.exceptions[0])
            except* (ValueError, KeyError) as problems:
                error = explain(problems.exceptions[0])
            except* Exception:
                log.exception("The connection to Home Assistant failed unexpectedly")
            if self._home:
                attempt = 0
            self._home = None
            self.sink.state_changed(DriverState.DISCONNECTED, error)
            log.warning("Home Assistant is not connected: %s", error)
            pause = RETRY_SECONDS[min(attempt, len(RETRY_SECONDS) - 1)]
            await asyncio.sleep(RETRY_WRONG_TOKEN if error == "ha_token" else pause)
            attempt += 1

    async def _session(self) -> None:
        """One connection from start to loss, which always ends with an exception."""
        async with open_connection(self.config) as home, asyncio.TaskGroup() as tasks:
            home.on_event = self._changed
            tasks.create_task(home.listen())
            await home.ask("subscribe_events", event_type="state_changed")
            await home.ask("get_states", handle=self._load)
            self._home = home
            self.sink.state_changed(DriverState.CONNECTED)

    def _load(self, states: list[Json]) -> None:
        self._states = {state["entity_id"]: state for state in states}

    def _changed(self, event: Json) -> None:
        entity, state = event["data"]["entity_id"], event["data"]["new_state"]
        if state is None:
            self._states.pop(entity, None)
        else:
            self._states[entity] = state
        if self._home:
            for point in self._by_entity.get(entity, []):
                self._report(point)

    def _report(self, point: DatapointSpec) -> None:
        if not point.readable:
            return
        state = self._states.get(point.options["entity"])
        if (
            state is None
            or state["state"] == UNAVAILABLE
            # Home Assistant only guesses what this device does.
            or state["attributes"].get("assumed_state")
        ):
            self.sink.value_lost(point.address)
            return
        try:
            value = read(point, state)
        except ValueError, TypeError:
            self.sink.value_lost(point.address)
            return
        if value is None:
            self.sink.value_absent(point.address)
        else:
            self.sink.value_reported(point.address, value)


def _order(point: DatapointSpec, value: Value) -> tuple[str, str, Json]:
    service, data = command(point, value)
    return service, point.options["entity"], data
