"""Devices with Modbus TCP: an inverter with battery and smart meter, and a grid analyser.

Unit 1 and 200 behave like a Fronius Verto Plus, unit 2 like a Janitza UMG. Started by the tests,
or for the browser tests with `python -m tests.fake_modbus 15020`.
"""

import asyncio
import contextlib
import struct
import sys

type Registers = dict[int, int]

NONE16 = 0x8000


def words(raw: bytes) -> list[int]:
    return list(struct.unpack(f">{len(raw) // 2}H", raw))


def text(value: str, registers: int) -> bytes:
    return value.encode().ljust(registers * 2, b"\0")


def model(number: int, length: int, parts: dict[int, bytes]) -> bytes:
    """`parts` by register, counted from the number of the model."""
    raw = bytearray(struct.pack(">HH", number, length) + bytes(length * 2))
    for at, part in parts.items():
        raw[at * 2 : at * 2 + len(part)] = part
    assert len(raw) == (length + 2) * 2
    return bytes(raw)


def common(maker: str, name: str) -> bytes:
    return model(1, 65, {2: text(maker, 16), 18: text(name, 16)})


def i16(number: int) -> bytes:
    return struct.pack(">h", number)


def u16(number: int) -> bytes:
    return struct.pack(">H", number)


def u32(number: int) -> bytes:
    return struct.pack(">I", number)


def f32(number: float) -> bytes:
    return struct.pack(">f", number)


def inverter(power: int, floating: bool = False) -> bytes:
    if floating:
        return model(113, 60, {22: f32(power), 32: f32(4_321_000)})
    return model(103, 50, {14: i16(power // 10), 15: i16(1), 24: u32(4_321_000), 26: i16(0)})


def strings(powers: list[int], names: list[str]) -> bytes:
    parts = {4: i16(-1), 8: u16(len(powers))}
    for number, (power, name) in enumerate(zip(powers, names, strict=True)):
        at = 10 + number * 20
        parts |= {at: u16(number + 1), at + 1: text(name, 8), at + 11: u16(power * 10)}
    return model(160, 8 + 20 * len(powers), parts)


def storage(level: float | None) -> bytes:
    raw = u16(0xFFFF) if level is None else u16(round(level * 100))
    return model(124, 24, {8: raw, 22: i16(-2)})


def meter(power: int, floating: bool = False) -> bytes:
    if floating:
        return model(213, 124, {28: f32(power), 60: f32(2_500_000), 68: f32(1_250_500)})
    parts = {18: i16(power), 22: i16(0), 38: u32(2_500_000), 46: u32(1_250_500), 54: i16(0)}
    return model(203, 105, parts)


def sunspec(*models: bytes, start: int = 40000) -> Registers:
    raw = b"SunS" + b"".join(models) + struct.pack(">HH", 0xFFFF, 0)
    return dict(enumerate(words(raw), start))


NAMES = ["MPPT 1", "MPPT 2", "MPPT 3", "StCha 4", "StDisCha 5"]


def verto(floating: bool = False, names: list[str] = NAMES, level: float | None = 65) -> Registers:
    return sunspec(
        common("Fronius", "Verto 25.0 Plus"),
        inverter(5200, floating),
        strings([3000, 1500, 0, 0, 900], names),
        storage(level),
    )


def smart_meter(power: int = -1200, floating: bool = False) -> Registers:
    return sunspec(common("Fronius", "Smart Meter TS 65A-3"), meter(power, floating))


def analyser() -> Registers:
    registers = dict.fromkeys(range(19000, 19120), 0) | dict.fromkeys(range(19400, 19500), 0)
    numbers = {19000: 230.5, 19002: 231, 19004: 229, 19012: 4, 19026: 2750, 19050: 50.02}
    numbers |= {19068: 9_876_500, 19076: 1000, 19400: 2, 19414: 460, 19452: 55_000}
    for address, number in numbers.items():
        registers |= dict(enumerate(words(f32(number)), address))
    return registers


class Modbus:
    def __init__(self) -> None:
        self.units: dict[int, Registers] = {1: verto(), 2: analyser(), 200: smart_meter()}
        self.silent = False
        self.connections = 0
        self.asked = 0
        self._writers: set[asyncio.StreamWriter] = set()
        self._server: asyncio.Server | None = None

    async def start(self, port: int = 0) -> int:
        self._server = await asyncio.start_server(self._talk, "127.0.0.1", port)
        number: int = self._server.sockets[0].getsockname()[1]
        return number

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            for writer in self._writers:
                writer.close()
            await self._server.wait_closed()
            self._server = None

    async def _talk(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connections += 1
        self._writers.add(writer)
        with contextlib.suppress(asyncio.IncompleteReadError, ConnectionError):
            while True:
                number, _, _, unit, function, address, count = struct.unpack(
                    ">HHHBBHH", await reader.readexactly(12)
                )
                self.asked += 1
                if self.silent:
                    continue
                answer = self._answer(unit, function, address, count)
                writer.write(struct.pack(">HHHB", number, 0, len(answer) + 1, unit) + answer)
                await writer.drain()
        self._writers.discard(writer)
        writer.close()

    def _answer(self, unit: int, function: int, address: int, count: int) -> bytes:
        registers = self.units.get(unit)
        if registers is None:
            return bytes((function | 0x80, 11))
        if function not in (3, 4):
            return bytes((function | 0x80, 1))
        try:
            values = [registers[at] for at in range(address, address + count)]
        except KeyError:
            return bytes((function | 0x80, 2))
        return bytes((function, count * 2)) + struct.pack(f">{count}H", *values)


async def _main(port: int) -> None:
    await Modbus().start(port)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(_main(int(sys.argv[1])))
