from .base import Driver
from .simulator import SimulatorDriver

DRIVER_TYPES: dict[str, type[Driver]] = {
    "simulator": SimulatorDriver,
}
