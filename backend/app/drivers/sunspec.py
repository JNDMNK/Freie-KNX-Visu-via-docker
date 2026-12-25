"""Reads inverters, batteries and meters that follow SunSpec, for example from Fronius.

The device lists its models one after the other, so nothing here depends on fixed addresses:
they change with the firmware and with the setting "float" or "int + SF" of the inverter.
https://github.com/sunspec/models, and for Fronius "GEN24 Modbus TCP & RTU", 42,0410,2649.
"""

import struct
from collections.abc import Iterable
from dataclasses import dataclass

from .modbus_client import ModbusClient, ModbusError, Refused
from .modbus_codec import decode, scaled

# Register numbers in the manuals count from 1, on the wire from 0.
STARTS = (40000, 50000, 0)
MARK = b"SunS"
END = 0xFFFF
MAX_MODELS = 60
COMMON = 1
INVERTER, INVERTER_FLOAT = range(101, 104), range(111, 114)
METER, METER_FLOAT = range(201, 205), range(211, 215)
STRINGS, STORAGE = 160, 124
NEEDED = {*INVERTER, *INVERTER_FLOAT, *METER, *METER_FLOAT, STRINGS, STORAGE}
KILO = 0.001

# What a unit reports, by names like "pv_power" or "string_power:2". None: nothing right now.
type Fields = dict[str, float | None]


@dataclass(frozen=True)
class Model:
    number: int
    address: int
    length: int  # in registers, with the two for number and length


class _Block:
    """The registers of one model, counted from its number."""

    def __init__(self, raw: bytes) -> None:
        self.raw = raw

    def _part(self, at: int, count: int) -> bytes:
        return self.raw[at * 2 : (at + count) * 2]

    def text(self, at: int, count: int) -> str:
        return self._part(at, count).split(b"\0")[0].decode(errors="replace").strip()

    def number(self, at: int, kind: str) -> float | None:
        """None as well for the values that mean "not implemented" in SunSpec."""
        size = 1 if kind.endswith("16") else 2
        raw = self._part(at, size)
        if len(raw) < size * 2:
            return None
        if kind.startswith("float"):
            return decode(raw, kind)
        missing = b"\x80" if kind.startswith("int") else b"\xff"
        filler = b"\0" if kind.startswith("int") else b"\xff"
        return None if raw == missing + filler * (size * 2 - 1) else decode(raw, kind)

    def power_of_ten(self, value: float | None, at: int, extra: float = 1) -> float | None:
        exponent = self.number(at, "int16")
        if exponent is None or not -10 <= exponent <= 10:
            return None
        return scaled(value, 10**exponent * extra)


async def find_models(client: ModbusClient, unit: int) -> list[Model]:
    """The list of models. Raises ModbusError, `modbus_no_sunspec` if there is none."""
    for start in STARTS:
        try:
            if await client.read(unit, start, 2) == MARK:
                break
        except Refused as refused:
            if str(refused) == "modbus_unit":
                raise
    else:
        raise ModbusError("modbus_no_sunspec")
    models = []
    address = start + 2
    for _ in range(MAX_MODELS):
        number, length = struct.unpack(">HH", await client.read(unit, address, 2))
        if number == END or length == 0:
            break
        models.append(Model(number, address, length + 2))
        address += length + 2
        if address > 0xFFFF - 2:
            break
    return models


async def _load(client: ModbusClient, unit: int, model: Model) -> _Block:
    raw = await client.read(unit, model.address, model.length)
    if struct.unpack(">HH", raw[:4]) != (model.number, model.length - 2):
        # Somebody changed the settings of the inverter: look for the models again.
        raise ModbusError("modbus_no_sunspec")
    return _Block(raw)


async def read_name(client: ModbusClient, unit: int, models: list[Model]) -> str:
    """Manufacturer and model."""
    for model in models:
        if model.number == COMMON:
            block = await _load(client, unit, model)
            return f"{block.text(2, 16)} {block.text(18, 16)}".strip()
    return ""


async def read_fields(client: ModbusClient, unit: int, models: list[Model]) -> Fields:
    blocks = {
        model.number: await _load(client, unit, model) for model in models if model.number in NEEDED
    }
    fields: Fields = {}
    for number, block in blocks.items():
        if number in INVERTER:
            fields["inverter_power"] = block.power_of_ten(block.number(14, "int16"), 15)
            fields["inverter_energy"] = block.power_of_ten(block.number(24, "uint32"), 26, KILO)
        elif number in INVERTER_FLOAT:
            fields["inverter_power"] = block.number(22, "float32")
            fields["inverter_energy"] = scaled(block.number(32, "float32"), KILO)
        elif number in METER:
            fields["meter_power"] = block.power_of_ten(block.number(18, "int16"), 22)
            fields["meter_export"] = block.power_of_ten(block.number(38, "uint32"), 54, KILO)
            fields["meter_import"] = block.power_of_ten(block.number(46, "uint32"), 54, KILO)
        elif number in METER_FLOAT:
            fields["meter_power"] = block.number(28, "float32")
            fields["meter_export"] = scaled(block.number(60, "float32"), KILO)
            fields["meter_import"] = scaled(block.number(68, "float32"), KILO)
        elif number == STORAGE:
            level = block.power_of_ten(block.number(8, "uint16"), 22)
            fields["battery_level"] = level if level is None or 0 <= level <= 100 else None
    if STRINGS in blocks:
        fields |= _read_strings(blocks[STRINGS], fields.get("battery_level") is not None)
    return fields


def _read_strings(block: _Block, battery: bool) -> Fields:
    """The inputs for direct current: the strings on the roof, and behind them the battery.

    Fronius adds one input for charging and one for discharging after the strings.
    """
    count = min(int(block.number(8, "uint16") or 0), (len(block.raw) // 2 - 10) // 20)
    names, powers = [], []
    for start in range(10, 10 + count * 20, 20):
        names.append(block.text(start + 1, 8).casefold().replace(" ", ""))
        powers.append(block.power_of_ten(block.number(start + 11, "uint16"), 4))
    charge = next((at for at, name in enumerate(names) if "stcha" in name), None)
    discharge = next((at for at, name in enumerate(names) if "stdischa" in name), None)
    if charge is None and discharge is None and battery and count >= 3:
        charge, discharge = count - 2, count - 1
    fields: Fields = {}
    strings = [at for at in range(count) if at not in (charge, discharge)]
    if strings:
        fields["pv_power"] = _sum(powers[at] for at in strings)
        for number, at in enumerate(strings, 1):
            fields[f"string_power:{number}"] = powers[at]
    if charge is not None and discharge is not None:
        taken, given = powers[charge], powers[discharge]
        fields["battery_power"] = _sum((given, -taken if taken else taken))
    return fields


def _sum(numbers: Iterable[float | None]) -> float | None:
    known = [number for number in numbers if number is not None]
    return scaled(sum(known), 1) if known else None
