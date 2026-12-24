"""Translates between KNX datapoint types and the neutral value types."""

from dataclasses import dataclass
from typing import Any

from xknx.dpt.dpt import DPTBase, DPTNumeric
from xknx.dpt.dpt_16 import DPTString
from xknx.dpt.payload import DPTArray, DPTBinary
from xknx.exceptions import XKNXException

from .base import DriverError, Value, ValueType

type Payload = DPTArray | DPTBinary

# Everything else of main type 1 is a plain on/off.
ONE_BIT = {
    7: ValueType.TRIGGER,  # step: used by the stop address of blinds
    8: ValueType.UP_DOWN,
    9: ValueType.OPEN_CLOSED,
    10: ValueType.SWITCH,
    16: ValueType.TRIGGER,
    17: ValueType.TRIGGER,
    19: ValueType.OPEN_CLOSED,
}
# 1.009 is the odd one out: 0 means open.
INVERTED = {"1.009"}
COUNTER_UNITS = {"counter pulses", "pulses"}


@dataclass(frozen=True)
class Codec:
    dpt: str
    value_type: ValueType
    unit: str | None
    transcoder: type[DPTBase] | None = None

    def encode(self, value: Value) -> Payload:
        if self.transcoder is None:
            return DPTBinary(int(bool(value) != (self.dpt in INVERTED)))
        try:
            return self.transcoder.to_knx(value)
        except XKNXException:
            raise DriverError("invalid_value") from None

    def decode(self, payload: Payload) -> Value:
        """Raises ValueError when the telegram does not fit the configured type."""
        if self.transcoder is None:
            if not isinstance(payload, DPTBinary) or payload.value > 1:
                raise ValueError("payload does not fit")
            if self.value_type is ValueType.TRIGGER:
                return True
            return bool(payload.value) != (self.dpt in INVERTED)
        try:
            value: Any = self.transcoder.from_knx(payload)
        except XKNXException:
            raise ValueError("payload does not fit") from None
        return str(value) if self.value_type is ValueType.TEXT else float(value)


def codec_for(dpt: str) -> Codec | None:
    """None when the type is malformed or not supported yet."""
    main_text, _, sub_text = dpt.strip().partition(".")
    if not main_text.isdecimal() or (sub_text and not sub_text.isdecimal()):
        return None
    main, sub = int(main_text), int(sub_text) if sub_text else None
    name = f"{main}.{sub:03d}" if sub is not None else str(main)
    if main == 1:
        return Codec(name, ONE_BIT.get(sub or 0, ValueType.SWITCH), None)
    transcoder = DPTBase.transcoder_by_dpt(main, sub) or DPTBase.transcoder_by_dpt(main)
    if transcoder is None:
        return None
    if issubclass(transcoder, DPTString):
        return Codec(name, ValueType.TEXT, None, transcoder)
    if not issubclass(transcoder, DPTNumeric):
        return None
    if name == "5.001":
        return Codec(name, ValueType.PERCENT, "%", transcoder)
    unit = None if transcoder.unit in COUNTER_UNITS else transcoder.unit
    return Codec(name, ValueType.NUMBER, unit, transcoder)
