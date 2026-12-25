"""Devices that talk through an MQTT broker, for example with Zigbee2MQTT, Tasmota or Shelly.

The broker keeps the last status of most devices and hands it over after connecting. A lost
connection gets a new client, so no command from before can be sent again.
"""

import asyncio
import contextlib
import logging
import socket
import ssl
from collections.abc import Iterable
from typing import Any

import aiomqtt
from paho.mqtt.reasoncodes import ReasonCode

from .base import DatapointSpec, Driver, DriverError, DriverSink, DriverState, Value
from .mqtt_codec import decode, encode, field_of, matches

log = logging.getLogger(__name__)
# The library writes topics and addresses, and nothing that the driver does not report itself.
_quiet = logging.getLogger("app.mqtt.library")
_quiet.setLevel(logging.CRITICAL)

TIMEOUT = 8.0
WRITE_TIMEOUT = 3.0
# The system gives a connection up when nobody confirms data any more, instead of delivering a
# command much later.
GIVE_UP_MS = 4000
KEEPALIVE = 15
RETRY_SECONDS = (3, 5, 10, 30)
WRONG_LOGIN = {134, 135}
# Enough for the moment after connecting, when all stored messages arrive at once.
MAX_WAITING = 20_000
MAX_COLLECTED = 5000


async def _client(config: dict[str, Any]) -> aiomqtt.Client:
    if "secret_error" in config:
        raise DriverError(config["secret_error"])
    tls = await asyncio.to_thread(ssl.create_default_context) if config.get("tls") else None
    return aiomqtt.Client(
        config["host"],
        config["port"],
        username=config.get("username") or None,
        password=config.get("password") or None,
        tls_context=tls,
        timeout=TIMEOUT,
        keepalive=KEEPALIVE,
        logger=_quiet,
        max_queued_incoming_messages=MAX_WAITING,
        socket_options=[(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, GIVE_UP_MS)],
    )


def explain(error: BaseException) -> str:
    """An error code the interface has a helpful text for."""
    match error:
        case DriverError():
            return str(error)
        case aiomqtt.MqttCodeError(rc=ReasonCode(value=code)) if code in WRONG_LOGIN:
            return "mqtt_login"
        case aiomqtt.MqttCodeError():
            return "mqtt_refused"
        case TimeoutError():
            return "mqtt_no_answer"
    if "certificate" in str(error).lower() or "ssl" in str(error).lower():
        return "mqtt_tls"
    return "mqtt_no_answer" if "timed out" in str(error).lower() else "mqtt_unreachable"


async def collect(
    config: dict[str, Any], topics: Iterable[str], seconds: float
) -> dict[str, bytes]:
    """Connects once and gathers the latest message of each topic. Raises DriverError."""
    found: dict[str, bytes] = {}
    try:
        async with await _client(config) as client:
            for topic in topics:
                # The broker may keep some of them for itself.
                with contextlib.suppress(aiomqtt.MqttCodeError):
                    await client.subscribe(topic)
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(seconds):
                    async for message in client.messages:
                        name = str(message.topic)
                        if isinstance(message.payload, bytes) and (
                            name in found or len(found) < MAX_COLLECTED
                        ):
                            found[name] = message.payload
    except (aiomqtt.MqttError, OSError, TimeoutError) as error:
        raise DriverError(explain(error)) from error
    return found


class MqttDriver(Driver):
    def __init__(
        self, config: dict[str, Any], sink: DriverSink, points: Iterable[DatapointSpec] = ()
    ) -> None:
        self._changed = asyncio.Event()
        super().__init__(config, sink, points)
        self._client: aiomqtt.Client | None = None
        self._task: asyncio.Task[None] | None = None
        # The latest messages of this connection.
        self._messages: dict[str, bytes] = {}

    def set_points(self, points: Iterable[DatapointSpec]) -> None:
        super().set_points(points)
        self._changed.set()

    async def start(self) -> None:
        self.sink.state_changed(DriverState.CONNECTING)
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def list_datapoints(self) -> list[DatapointSpec]:
        return []  # they come from the search or from the admin

    async def read(self, address: str) -> None:
        """MQTT has no way to ask. The broker sends what it knows by itself."""
        if self._client is None:
            raise DriverError("not_connected")
        if point := self.points.get(address):
            self._report(point)

    async def write(self, address: str, value: Value) -> None:
        client, point = self._client, self.points.get(address)
        if client is None or point is None:
            raise DriverError("not_connected")
        if not self._available(point):
            raise DriverError("device_offline")
        try:
            # Level 1: the broker confirms it. Never retained, or it would come again later.
            await client.publish(
                point.options["topic"], encode(point, value), qos=1, timeout=WRITE_TIMEOUT
            )
        except (aiomqtt.MqttCodeError, ValueError) as error:
            raise DriverError("write_failed") from error
        except aiomqtt.MqttError as error:
            raise DriverError("write_unclear") from error

    async def _run(self) -> None:
        attempt = 0
        while True:
            error = "mqtt_failed"
            try:
                await self._session()
            except* (DriverError, aiomqtt.MqttError, OSError, TimeoutError) as problems:
                error = "mqtt_connection_lost" if self._client else explain(problems.exceptions[0])
            except* Exception:
                log.exception("The MQTT connection failed unexpectedly")
            if self._client:
                attempt = 0
            self._client = None
            self.sink.state_changed(DriverState.DISCONNECTED, error)
            log.warning("MQTT is not connected: %s", error)
            await asyncio.sleep(RETRY_SECONDS[min(attempt, len(RETRY_SECONDS) - 1)])
            attempt += 1

    async def _session(self) -> None:
        """One connection from start to loss, which always ends with an exception."""
        self._messages.clear()
        async with await _client(self.config) as client:
            self._client = client
            self.sink.state_changed(DriverState.CONNECTED)
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self._keep_subscribed(client))
                async for message in client.messages:
                    if isinstance(message.payload, bytes):
                        self._received(str(message.topic), message.payload)

    def _topics(self) -> set[str]:
        return {
            source["topic"]
            for point in self.points.values()
            for source in (*([point.options] if point.readable else []), *_availability(point))
        }

    async def _keep_subscribed(self, client: aiomqtt.Client) -> None:
        known: set[str] = set()
        while True:
            self._changed.clear()
            wanted = self._topics()
            for topic in wanted - known:
                try:
                    await client.subscribe(topic, qos=1)
                except aiomqtt.MqttCodeError as error:
                    if error.rc == 4:  # not connected any more
                        raise
                    log.warning("The MQTT broker refused a subscription")
            for topic in known - wanted:
                await client.unsubscribe(topic)
                self._messages.pop(topic, None)
            known = wanted
            await self._changed.wait()

    def _received(self, topic: str, payload: bytes) -> None:
        self._messages[topic] = payload
        for point in self.points.values():
            if any(source["topic"] == topic for source in _availability(point)) or (
                point.readable and point.options["topic"] == topic
            ):
                self._report(point)

    def _report(self, point: DatapointSpec) -> None:
        payload = self._messages.get(point.options["topic"])
        if payload is None or not point.readable:
            return
        try:
            value = decode(point, payload)
        except ValueError, RecursionError:
            self.sink.value_lost(point.address)
            return
        if value is not None:
            self.sink.value_reported(point.address, value)
        if not self._available(point):
            self.sink.value_lost(point.address)

    def _available(self, point: DatapointSpec) -> bool:
        """Many devices say when they are gone, then their last status counts no longer."""
        states = []
        for source in _availability(point):
            payload = self._messages.get(source["topic"])
            if payload is None:
                continue
            with contextlib.suppress(ValueError, RecursionError):
                value = field_of(payload, source.get("path", ""))
                states.append(value is None or matches(value, source) is not False)
        if point.options.get("available_if") == "any":
            return not states or any(states)
        return all(states)


def _availability(point: DatapointSpec) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = point.options.get("availability", [])
    return found
