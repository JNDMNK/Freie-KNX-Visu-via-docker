from .base import Driver
from .home_assistant import HomeAssistantDriver
from .knx import KnxDriver
from .modbus import ModbusDriver
from .mqtt import MqttDriver
from .simulator import SimulatorDriver

DRIVER_TYPES: dict[str, type[Driver]] = {
    "home_assistant": HomeAssistantDriver,
    "knx": KnxDriver,
    "modbus": ModbusDriver,
    "mqtt": MqttDriver,
    "simulator": SimulatorDriver,
}
