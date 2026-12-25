"""What inverters and meters offer over Modbus, for the admin to choose from.

The name of a value is a code like "pv_power" or "string_power:2". Its text is in the interface.
"""

import math
from collections.abc import Iterator, Mapping
from typing import Any

from .drivers.base import DatapointSpec, ValueType
from .drivers.modbus import HOUSE
from .drivers.modbus_client import ModbusClient, ModbusError, Refused
from .drivers.modbus_codec import address_of, decode
from .drivers.sunspec import KILO, Fields, find_models, read_fields, read_name
from .found_devices import Found

NUMBER, PERCENT = ValueType.NUMBER, ValueType.PERCENT

# The first smart meter behind an inverter from Fronius: today, and with the older Datamanager.
FRONIUS_METERS = (200, 240)
MAX_METERS = 5

# Janitza: the same layout for all current meters, in float32. Big blocks follow every 100
# registers, one for each group of current transformers.
JANITZA_START = 19000
JANITZA_SIZE = 78
VOLTAGES = {f"voltage:{phase}": (phase - 1) * 2 for phase in (1, 2, 3)}
FREQUENCY = 50
CURRENTS = {f"current:{phase}": 10 + phase * 2 for phase in (1, 2, 3)}
# Sum of the power, energy consumed and delivered. The further groups have no frequency in between.
FIRST_GROUP = (26, 68, 76)
GROUP = (14, 52, 60)
GROUP_SIZE = 62
GROUPS = {
    "2": 19200,
    **{
        f"{module + 1}.{group + 1}": 19400 + 200 * module + 100 * group
        for module in range(10)
        for group in range(2)
    },
}


def found(
    device: Mapping[str, Any],
    name: str,
    unit: str,
    options: Mapping[str, Any],
    kind: str = "value",
    value_type: ValueType = NUMBER,
) -> Found:
    options = {"device": device["id"], **options}
    address = address_of(options)
    spec = DatapointSpec(address, name, value_type, unit, readable=True, options=options)
    return Found(f"modbus/{address}", kind, name, device["name"], {"value": spec})


async def find_values(client: ModbusClient, device: Mapping[str, Any]) -> list[Found]:
    """Raises ModbusError. Devices of another kind have nothing to offer by themselves."""
    if device["kind"] == "sunspec":
        return await _find_sunspec(client, device)
    if device["kind"] == "janitza":
        return await _find_janitza(client, device)
    return []


async def _find_sunspec(client: ModbusClient, device: Mapping[str, Any]) -> list[Found]:
    unit = device["unit"]
    models = await find_models(client, unit)
    fields = await read_fields(client, unit, models)
    result = list(_from_fields(device, unit, fields))
    if "meter_power" in fields or not (await read_name(client, unit, models)).startswith("Fronius"):
        return result
    for first in FRONIUS_METERS:
        for meter in range(first, first + MAX_METERS):
            try:
                fields = await read_fields(client, meter, await find_models(client, meter))
            except ModbusError:
                break
            if "meter_power" not in fields:
                break
            if meter == first:
                options = {"unit": unit, "field": HOUSE, "meter": meter}
                result.append(found(device, HOUSE, "W", options))
            result += _from_fields(device, meter, fields, "" if meter == first else str(meter))
        if any(item.name == "meter_power" for item in result):
            break
    return result


def _from_fields(
    device: Mapping[str, Any], unit: int, fields: Fields, number: str = ""
) -> Iterator[Found]:
    for field, value in fields.items():
        # Without a value it does not exist here. An inverter has none at night either.
        if value is None and not field.startswith(("inverter_", "pv_", "string_")):
            continue
        name = f"{field}:{number}" if number else field
        options = {"unit": unit, "field": field}
        if field == "battery_level":
            yield found(device, name, "%", options, value_type=PERCENT)
        elif field.endswith("_power") or field.startswith("string_"):
            yield found(device, name, "W", options)
        else:
            yield found(device, name, "kWh", options, "meter")


async def _find_janitza(client: ModbusClient, device: Mapping[str, Any]) -> list[Found]:
    unit = device["unit"]
    try:
        raw = await client.read(unit, JANITZA_START, JANITZA_SIZE)
    except Refused as refused:
        raise ModbusError(
            "modbus_unit" if str(refused) == "modbus_unit" else "modbus_no_janitza"
        ) from refused
    # The frequency shows whether these are really the values this list expects.
    frequency = decode(raw[FREQUENCY * 2 :][:4], "float32")
    if frequency is None or not 40 <= frequency <= 70:
        raise ModbusError("modbus_no_janitza")

    def register(name: str, at: int, measure: str) -> Found:
        energy = measure == "kWh"
        options = {
            "unit": unit,
            "function": 3,
            "register": at,
            "type": "float32",
            "swapped": False,
            "factor": KILO if energy else 1,
        }
        return found(device, name, measure, options, "meter" if energy else "value")

    def group(start: int, places: tuple[int, int, int], end: str) -> Iterator[Found]:
        power, consumed, delivered = places
        yield register(f"group_power{end}", start + power, "W")
        yield register(f"group_import{end}", start + consumed, "kWh")
        yield register(f"group_export{end}", start + delivered, "kWh")

    result = list(group(JANITZA_START, FIRST_GROUP, ""))
    result += [register(name, JANITZA_START + at, "V") for name, at in VOLTAGES.items()]
    result += [register(name, JANITZA_START + at, "A") for name, at in CURRENTS.items()]
    result.append(register("frequency", JANITZA_START + FREQUENCY, "Hz"))
    for number, start in GROUPS.items():
        try:
            raw = await client.read(unit, start, GROUP_SIZE)
        except Refused:
            continue  # this module is not there
        except ModbusError:
            break
        if _measures(raw):
            result += group(start, GROUP, f":{number}")
    return result


def _measures(raw: bytes) -> bool:
    numbers = [decode(raw[at * 2 :][:4], "float32") for at in (0, 2, 4, *GROUP)]
    return all(number is not None and abs(number) < 1e12 for number in numbers) and any(
        number and not math.isclose(number, 0, abs_tol=1e-9) for number in numbers
    )
