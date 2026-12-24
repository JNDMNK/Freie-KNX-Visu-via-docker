"""A KNX/IP tunnelling server on localhost with a light behind it, over real UDP."""

import asyncio
import sys

from xknx.cemi.cemi_frame import CEMIFrame, CEMILData
from xknx.cemi.const import CEMIMessageCode
from xknx.dpt.payload import DPTArray, DPTBinary
from xknx.knxip import (
    ConnectionStateRequest,
    ConnectionStateResponse,
    ConnectRequest,
    ConnectResponse,
    ConnectResponseData,
    DisconnectRequest,
    DisconnectResponse,
    ErrorCode,
    KNXIPFrame,
    TunnellingAck,
    TunnellingRequest,
)
from xknx.knxip.body import KNXIPBody
from xknx.telegram import GroupAddress, IndividualAddress, Telegram
from xknx.telegram.apci import GroupValueRead, GroupValueResponse, GroupValueWrite

type Payload = DPTArray | DPTBinary

CLIENT = IndividualAddress("1.1.250")
ACTUATOR = IndividualAddress("1.1.5")
CHANNEL = 7


class FakeGateway(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.port = 0
        self.client: tuple[str, int] | None = None
        self.connections = 0
        self.no_free_tunnel = False
        self.silent = False
        self.received: list[Telegram] = []
        # Answers read requests; a write to a key of `links` is reported on its value.
        self.values: dict[str, Payload] = {}
        self.links: dict[str, str] = {}
        self._sequence = 0
        self._transport: asyncio.DatagramTransport | None = None

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        self._transport, _ = await loop.create_datagram_endpoint(
            lambda: self, local_addr=("127.0.0.1", self.port)
        )
        self.port = self._transport.get_extra_info("sockname")[1]

    async def stop(self) -> None:
        if self._transport:
            self._transport.close()

    def writes(self) -> list[tuple[str, Payload]]:
        return [
            (str(telegram.destination_address), telegram.payload.value)
            for telegram in self.received
            if isinstance(telegram.payload, GroupValueWrite)
        ]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if self.silent:
            return
        body = KNXIPFrame.from_knx(data)[0].body
        match body:
            case ConnectRequest():
                status = ErrorCode.E_NO_ERROR
                if self.no_free_tunnel:
                    status = ErrorCode.E_NO_MORE_CONNECTIONS
                else:
                    self.client, self._sequence = addr, 0
                    self.connections += 1
                crd = ConnectResponseData(individual_address=CLIENT)
                self._send(ConnectResponse(CHANNEL, status, crd=crd), addr)
            case ConnectionStateRequest():
                self._send(ConnectionStateResponse(CHANNEL), addr)
            case DisconnectRequest():
                self.client = None
                self._send(DisconnectResponse(CHANNEL), addr)
            case TunnellingRequest():
                self._send(TunnellingAck(CHANNEL, body.sequence_counter), addr)
                self._from_client(body.raw_cemi)

    def report(self, address: str, payload: Payload, response: bool = False) -> None:
        """Something on the bus speaks, for example an actuator or a wall switch."""
        self.values[address] = payload
        apci = GroupValueResponse(payload) if response else GroupValueWrite(payload)
        telegram = Telegram(GroupAddress(address), payload=apci, source_address=ACTUATOR)
        data = CEMILData.init_from_telegram(telegram)
        self._to_client(CEMIFrame(code=CEMIMessageCode.L_DATA_IND, data=data))

    def hang_up(self) -> None:
        if self.client:
            self._send(DisconnectRequest(CHANNEL), self.client)
            self.client = None

    def _from_client(self, raw: bytes) -> None:
        frame = CEMIFrame.from_knx(raw)
        assert isinstance(frame.data, CEMILData)
        telegram = frame.data.telegram()
        self.received.append(telegram)
        frame.code = CEMIMessageCode.L_DATA_CON
        self._to_client(frame)
        address = str(telegram.destination_address)
        if isinstance(telegram.payload, GroupValueRead) and address in self.values:
            self.report(address, self.values[address], response=True)
        if isinstance(telegram.payload, GroupValueWrite) and address in self.links:
            self.report(self.links[address], telegram.payload.value)

    def _to_client(self, frame: CEMIFrame) -> None:
        if self.client:
            self._send(TunnellingRequest(CHANNEL, self._sequence, frame.to_knx()), self.client)
            self._sequence = (self._sequence + 1) % 256

    def _send(self, body: KNXIPBody, addr: tuple[str, int]) -> None:
        assert self._transport
        self._transport.sendto(KNXIPFrame.init_from_body(body).to_knx(), addr)


async def main(port: int) -> None:
    """A gateway for the browser tests: a light with its status, and a temperature."""
    gateway = FakeGateway()
    gateway.port = port
    gateway.links = {"1/0/1": "1/4/1"}
    gateway.values = {"1/4/1": DPTBinary(0), "3/1/1": DPTArray((0x0C, 0x33))}
    await gateway.start()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1])))
