"""KNX over IP with xknx: tunnelling, routing and their secure variants.

xknx can hold telegrams back while it reconnects and send them later. That must never
happen here, so every connection gets a fresh XKNX object without automatic reconnect,
telegrams bypass its queue, and this driver reconnects by itself.
"""

import asyncio
import base64
import binascii
import contextlib
import logging
import tempfile
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from xknx import XKNX
from xknx.core.connection_state import XknxConnectionState
from xknx.dpt.payload import DPTBinary
from xknx.exceptions import (
    CommunicationError,
    CouldNotParseAddress,
    InvalidSecureConfiguration,
    IPSecureError,
    RequestResponseError,
    XKNXException,
)
from xknx.io import ConnectionConfig, ConnectionType, GatewayScanner, SecureConfig
from xknx.knxip import ErrorCode
from xknx.secure.keyring import Keyring, sync_load_keyring
from xknx.telegram import GroupAddress, Telegram, TelegramDirection
from xknx.telegram.apci import APCI, GroupValueRead, GroupValueResponse, GroupValueWrite

from ..models import utcnow
from .base import DatapointSpec, Driver, DriverError, DriverSink, DriverState, Value
from .knx_dpt import Codec, Payload, codec_for

log = logging.getLogger(__name__)

CONNECT_TIMEOUT = 15.0
STOP_TIMEOUT = 5.0
RETRY_SECONDS = (3, 5, 10, 30)
MONITOR_SIZE = 500

MODES = {
    "tunnel_udp": ConnectionType.TUNNELING,
    "tunnel_tcp": ConnectionType.TUNNELING_TCP,
    "tunnel_secure": ConnectionType.TUNNELING_TCP_SECURE,
    "routing": ConnectionType.ROUTING,
    "routing_secure": ConnectionType.ROUTING_SECURE,
}


@dataclass(frozen=True)
class TelegramRecord:
    number: int
    at: datetime
    outgoing: bool
    source: str
    address: str
    name: str | None
    kind: str
    value: Value | None
    unit: str | None
    raw: str


def normalize_address(text: str) -> str:
    """Group address as main/middle/sub. Raises ValueError."""
    if len(text) > 20:
        raise ValueError("invalid_address")
    try:
        address = GroupAddress(text.strip())
    except CouldNotParseAddress:
        raise ValueError("invalid_address") from None
    if address.raw == 0:
        raise ValueError("invalid_address")
    return str(address)


def load_keyring(content: str, password: str) -> Keyring:
    """Raises DriverError. The library reads files only, so the content visits one briefly."""
    try:
        data = base64.b64decode(content, validate=True)
        with tempfile.NamedTemporaryFile(suffix=".knxkeys") as file:
            file.write(data)
            file.flush()
            return sync_load_keyring(file.name, password)
    except binascii.Error, InvalidSecureConfiguration, OSError:
        raise DriverError("keyring_unreadable") from None
    except Exception:
        # Broken XML raises whatever the parser likes. The details may quote the file.
        raise DriverError("keyring_unreadable") from None


async def _connection_config(config: dict[str, Any]) -> ConnectionConfig:
    if "secret_error" in config:
        raise DriverError(config["secret_error"])
    secure = None
    if config.get("keyring"):
        keyring = await asyncio.to_thread(
            load_keyring, config["keyring"], config.get("keyring_password", "")
        )
        secure = SecureConfig(keyring=keyring)
    elif config["mode"].endswith("_secure"):
        raise DriverError("keyring_missing")
    return ConnectionConfig(
        connection_type=MODES[config["mode"]],
        gateway_ip=config.get("host") or None,
        gateway_port=config.get("port") or 3671,
        route_back=bool(config.get("route_back", True)),
        individual_address=config.get("individual_address") or None,
        multicast_group=config.get("multicast_group") or "224.0.23.12",
        auto_reconnect=False,
        secure_config=secure,
    )


def explain(error: BaseException) -> str:
    """An error code the interface has a helpful text for."""
    seen: BaseException | None = error
    while seen is not None:
        match seen:
            case DriverError():
                return str(seen)
            case InvalidSecureConfiguration():
                return "knx_secure_config"
            case IPSecureError():
                return "knx_secure_refused"
            case RequestResponseError(error_code=ErrorCode.E_NO_MORE_CONNECTIONS):
                return "knx_no_free_tunnel"
            case RequestResponseError(error_code=None):
                return "knx_no_answer"
            case RequestResponseError():
                return "knx_refused"
            case TimeoutError():
                return "knx_no_answer"
            case OSError():
                return "knx_unreachable"
        seen = seen.__cause__
    if isinstance(error, XKNXException) and "resolve" in str(error):
        return "knx_unknown_host"
    return "knx_failed"


async def _close(xknx: XKNX) -> None:
    try:
        async with asyncio.timeout(STOP_TIMEOUT):
            if xknx.started.is_set():
                await xknx.stop()
            else:
                await xknx.knxip_interface.stop()
    except (TimeoutError, XKNXException, OSError) as error:
        log.info("KNX connection did not close cleanly: %s", type(error).__name__)


async def check_connection(config: dict[str, Any]) -> None:
    """Connect once and disconnect again. Raises DriverError with a code."""
    xknx = XKNX(connection_config=await _connection_config(config))
    try:
        async with asyncio.timeout(CONNECT_TIMEOUT):
            await xknx.start()
    except (XKNXException, TimeoutError, OSError) as error:
        raise DriverError(explain(error)) from error
    finally:
        await _close(xknx)


async def search_gateways() -> list[dict[str, Any]]:
    """Multicast search. Finds nothing from a Docker bridge network."""
    try:
        found = await GatewayScanner(XKNX(), timeout_in_seconds=3).scan()
    except (XKNXException, OSError) as error:
        raise DriverError("knx_search_failed") from error
    return [
        {
            "name": gateway.name,
            "host": gateway.ip_addr,
            "port": gateway.port,
            "tunnel_udp": gateway.supports_tunnelling and not gateway.tunnelling_requires_secure,
            "tunnel_tcp": gateway.supports_tunnelling_tcp
            and not gateway.tunnelling_requires_secure,
            "tunnel_secure": bool(gateway.tunnelling_requires_secure),
            "routing": gateway.supports_routing and not gateway.routing_requires_secure,
        }
        for gateway in found
    ]


class KnxDriver(Driver):
    # KNX TP carries about 50 telegrams a second; leave most of that to the house.
    read_interval = 0.1

    def __init__(
        self, config: dict[str, Any], sink: DriverSink, points: Iterable[DatapointSpec] = ()
    ) -> None:
        self._codecs: dict[str, Codec] = {}
        super().__init__(config, sink, points)
        self._xknx: XKNX | None = None
        self._task: asyncio.Task[None] | None = None
        self._telegrams: deque[TelegramRecord] = deque(maxlen=MONITOR_SIZE)
        self._count = 0

    def set_points(self, points: Iterable[DatapointSpec]) -> None:
        super().set_points(points)
        self._codecs = {
            address: codec
            for address, point in self.points.items()
            if (codec := codec_for(str(point.options.get("dpt", ""))))
        }

    async def start(self) -> None:
        self.sink.state_changed(DriverState.CONNECTING)
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def list_datapoints(self) -> list[DatapointSpec]:
        return []  # they come from the project import or from the admin

    async def read(self, address: str) -> None:
        await self._send(address, GroupValueRead())

    async def write(self, address: str, value: Value) -> None:
        codec = self._codecs.get(address)
        if codec is None:
            raise DriverError("dpt_unsupported")
        await self._send(address, GroupValueWrite(codec.encode(value)))

    def telegrams(self, after: int = 0) -> list[TelegramRecord]:
        """For the bus monitor: what happened since the given number."""
        return [record for record in self._telegrams if record.number > after]

    async def _run(self) -> None:
        attempt = 0
        while True:
            error = "knx_failed"
            try:
                if await self._session():
                    attempt = 0
                    error = "knx_connection_lost"
            except (DriverError, XKNXException, TimeoutError, OSError) as problem:
                error = explain(problem)
            except Exception:
                log.exception("KNX connection failed unexpectedly")
            self.sink.state_changed(DriverState.DISCONNECTED, error)
            log.warning("KNX is not connected: %s", error)
            await asyncio.sleep(RETRY_SECONDS[min(attempt, len(RETRY_SECONDS) - 1)])
            attempt += 1

    async def _session(self) -> bool:
        """One connection from start to loss. Returns True if it was established."""
        lost = asyncio.Event()

        def state_changed(state: XknxConnectionState) -> None:
            if state is XknxConnectionState.DISCONNECTED:
                # At once, not when the task gets its turn: commands must be refused now.
                self._xknx = None
                lost.set()

        xknx = XKNX(connection_config=await _connection_config(self.config))
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                await xknx.start()
            xknx.connection_manager.register_connection_state_changed_cb(state_changed)
            xknx.telegram_queue.register_telegram_received_cb(self._received)
            if xknx.connection_manager.state is XknxConnectionState.CONNECTED:
                self._xknx = xknx
                self.sink.state_changed(DriverState.CONNECTED)
                await lost.wait()
            return True
        finally:
            self._xknx = None
            await _close(xknx)

    async def _send(self, address: str, payload: APCI) -> None:
        xknx = self._xknx
        if xknx is None:
            raise DriverError("not_connected")
        telegram = Telegram(destination_address=GroupAddress(address), payload=payload)
        try:
            # Not xknx.telegrams: that queue could deliver late and hides errors.
            await xknx.cemi_handler.send_telegram(telegram)
        except (CommunicationError, XKNXException, OSError) as error:
            raise DriverError("write_failed") from error
        self._record(telegram, str(xknx.current_address))

    def _received(self, telegram: Telegram) -> None:
        if telegram.direction is not TelegramDirection.INCOMING:
            return
        self._record(telegram, str(telegram.source_address))
        # Routing can hand our own multicast back. That is no report from an actuator.
        xknx = self._xknx
        if xknx is None or telegram.source_address == xknx.current_address:
            return
        payload = telegram.payload
        address = str(telegram.destination_address)
        codec = self._codecs.get(address)
        if codec is None or not isinstance(payload, GroupValueWrite | GroupValueResponse):
            return
        try:
            self.sink.value_reported(address, codec.decode(payload.value))
        except ValueError:
            log.warning("A telegram does not fit the datapoint type configured for %s", address)

    def _record(self, telegram: Telegram, source: str) -> None:
        payload = telegram.payload
        data: Payload | None = None
        if isinstance(payload, GroupValueWrite | GroupValueResponse):
            kind = "write" if isinstance(payload, GroupValueWrite) else "response"
            data = payload.value
        elif isinstance(payload, GroupValueRead):
            kind = "read"
        else:
            return
        address = str(telegram.destination_address)
        codec, point = self._codecs.get(address), self.points.get(address)
        value: Value | None = None
        if codec and data is not None:
            with contextlib.suppress(ValueError):
                value = codec.decode(data)
        if data is None:
            raw = ""
        elif isinstance(data, DPTBinary):
            raw = f"{data.value:02x}"
        else:
            raw = bytes(data.value).hex(" ")
        self._count += 1
        self._telegrams.append(
            TelegramRecord(
                number=self._count,
                at=utcnow(),
                outgoing=telegram.direction is TelegramDirection.OUTGOING,
                source=source,
                address=address,
                name=point.name if point else None,
                kind=kind,
                value=value,
                unit=codec.unit if codec else None,
                raw=raw,
            )
        )
