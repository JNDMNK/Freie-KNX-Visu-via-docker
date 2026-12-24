from .base import Driver
from .knx import KnxDriver
from .simulator import SimulatorDriver

DRIVER_TYPES: dict[str, type[Driver]] = {
    "knx": KnxDriver,
    "simulator": SimulatorDriver,
}
