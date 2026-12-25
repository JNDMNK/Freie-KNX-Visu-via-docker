"""Translates registers into numbers."""

import math
import struct
from collections.abc import Mapping
from typing import Any

FORMATS = {
    "int16": "h",
    "uint16": "H",
    "int32": "i",
    "uint32": "I",
    "int64": "q",
    "uint64": "Q",
    "float32": "f",
    "float64": "d",
}


def size_of(kind: str) -> int:
    """How many registers the value takes."""
    return struct.calcsize(FORMATS[kind]) // 2


def decode(raw: bytes, kind: str, swapped: bool = False) -> float | None:
    """The number, or None if the device says that it has none. `swapped`: low word first."""
    if swapped:
        raw = b"".join(raw[at : at + 2] for at in range(len(raw) - 2, -1, -2))
    number = float(struct.unpack(f">{FORMATS[kind]}", raw)[0])
    return number if math.isfinite(number) else None


def scaled(number: float | None, factor: float) -> float | None:
    if number is None:
        return None
    # The factor 0.001 must not turn 1234 into 1.2340000000000002.
    result = float(f"{number * factor:.10g}")
    return result if math.isfinite(result) else None


def address_of(options: Mapping[str, Any]) -> str:
    """Another address for everything that makes it another value."""
    base = f"{options['device']}/{options['unit']}"
    if "field" in options:
        return f"{base}/{options['field']}"
    order = "-swapped" if options["swapped"] else ""
    return (
        f"{base}/{options['function']}/{options['register']}"
        f"/{options['type']}{order}*{options['factor']:g}"
    )
