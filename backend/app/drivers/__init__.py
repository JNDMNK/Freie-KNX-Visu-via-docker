from .base import Driver
from .knx import KnxDriver
from .mqtt import MqttDriver
from .simulator import SimulatorDriver

DRIVER_TYPES: dict[str, type[Driver]] = {
    "knx": KnxDriver,
    "mqtt": MqttDriver,
    "simulator": SimulatorDriver,
}
