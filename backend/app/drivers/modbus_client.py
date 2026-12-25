"""Reading registers over Modbus TCP. There is no function to write on purpose.

https://modbus.org/specs.php: "MODBUS Application Protocol" and "MODBUS Messaging on TCP/IP".
"""

import asyncio
import struct

from .base import DriverError

HOLDING, INPUT = 3, 4
TIMEOUT = 3.0
MAX_REGISTERS = 120  # the protocol allows 125, some devices a little less
# What a device or a gateway answers when nobody has this unit id.
NOBODY = (10, 11)


class ModbusError(DriverError):
    """Carries a code that the interface has a helpful text for."""


class Refused(ModbusError):
    """The device answered, but not with values."""

    def __init__(self, reason: int) -> None:
        super().__init__("modbus_unit" if reason in NOBODY else "modbus_refused")


class ModbusClient:
    """One connection, opened when it is needed. Questions wait for each other."""

    def __init__(self, host: str, port: int) -> None:
        self._host, self._port = host, port
        self._lock = asyncio.Lock()
        self._streams: tuple[asyncio.StreamReader, asyncio.StreamWriter] | None = None
        self._number = 0

    async def connect(self) -> None:
        async with self._lock:
            await self._open()

    async def _open(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        # A device that closed the connection has said so by now.
        if self._streams and self._streams[0].at_eof():
            self.close()
        if self._streams is None:
            try:
                async with asyncio.timeout(TIMEOUT):
                    self._streams = await asyncio.open_connection(self._host, self._port)
            except (OSError, UnicodeError) as error:  # includes the timeout
                raise ModbusError("modbus_unreachable") from error
        return self._streams

    def close(self) -> None:
        if self._streams:
            self._streams[1].close()
            self._streams = None

    async def read(self, unit: int, address: int, count: int, function: int = HOLDING) -> bytes:
        """The registers as they are on the wire, two bytes each. Raises ModbusError."""
        parts = []
        for start in range(address, address + count, MAX_REGISTERS):
            size = min(MAX_REGISTERS, address + count - start)
            async with self._lock:
                parts.append(await self._ask(unit, start, size, function))
        return b"".join(parts)

    async def _ask(self, unit: int, address: int, count: int, function: int) -> bytes:
        reader, writer = await self._open()
        self._number = (self._number + 1) % 0x10000
        try:
            async with asyncio.timeout(TIMEOUT):
                writer.write(
                    struct.pack(">HHHBBHH", self._number, 0, 6, unit, function, address, count)
                )
                await writer.drain()
                number, protocol, length = struct.unpack(">HHH", await reader.readexactly(6))
                if (number, protocol) != (self._number, 0) or not 3 <= length <= 254:
                    raise ModbusError("modbus_other_server")
                answer = (await reader.readexactly(length))[1:]
        except TimeoutError as error:
            self.close()
            raise ModbusError("modbus_no_answer") from error
        except (OSError, asyncio.IncompleteReadError) as error:
            self.close()
            raise ModbusError("modbus_connection_lost") from error
        except BaseException:
            # A late answer must never be taken for the answer to the next question.
            self.close()
            raise
        if answer[0] == function | 0x80:
            raise Refused(answer[1])
        if answer[0] != function or answer[1] != count * 2 or len(answer) != 2 + count * 2:
            self.close()
            raise ModbusError("modbus_other_server")
        return answer[2:]
