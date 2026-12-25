import asyncio
import base64
import os
import time
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession
from xknx.dpt.payload import DPTArray, DPTBinary

from app.access import Access
from app.config import Settings
from app.driver_setup import find_driver
from app.drivers import knx
from app.drivers.base import (
    DatapointSpec,
    Driver,
    DriverError,
    DriverSink,
    Value,
    ValueType,
    check_value,
)
from app.drivers.knx import KnxDriver, check_connection, normalize_address
from app.drivers.knx_dpt import codec_for
from app.live import LiveHub, Point, Reading, WriteRefused
from app.secret_box import SecretBox, SecretsUnreadable, load_secret_box

from .conftest import MakeClient
from .fake_gateway import FakeGateway

LIGHT, LIGHT_STATUS, TEMPERATURE = "1/0/1", "1/4/1", "3/1/1"
EVERYTHING = Access(everything=True)


def spec(address: str, dpt: str, readable: bool = False) -> DatapointSpec:
    codec = codec_for(dpt)
    assert codec
    return DatapointSpec(
        address,
        f"Point {address}",
        codec.value_type,
        codec.unit,
        readable=readable,
        writable=not readable,
        options={"dpt": dpt},
    )


POINTS = [
    Point(1, 1, spec(LIGHT, "1.001")),
    Point(2, 1, spec(LIGHT_STATUS, "1.001", readable=True)),
    Point(3, 1, spec(TEMPERATURE, "9.001", readable=True)),
]


def config(gateway: FakeGateway, **changes: object) -> dict[str, Any]:
    return {"mode": "tunnel_udp", "host": "127.0.0.1", "port": gateway.port, **changes}


async def until(condition: Callable[[], bool], seconds: float = 8) -> None:
    async with asyncio.timeout(seconds):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.01)


def reading(hub: LiveHub, point_id: int) -> tuple[object, str]:
    found: Reading = hub._readings[point_id]
    return found.value, found.state


def with_house(
    scenario: Callable[[FakeGateway, LiveHub], Awaitable[None]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(knx, "RETRY_SECONDS", (0.05,))

    async def run() -> None:
        gateway = FakeGateway()
        gateway.links[LIGHT] = LIGHT_STATUS
        gateway.values = {LIGHT_STATUS: DPTBinary(0), TEMPERATURE: DPTArray((0x0C, 0x1A))}
        await gateway.start()
        hub = LiveHub()

        def factory(sink: DriverSink) -> Driver:
            return KnxDriver(config(gateway), sink, [point.spec for point in POINTS])

        await hub.add_driver(1, "knx", "KNX", POINTS, factory)
        try:
            await until(lambda: reading(hub, 3)[1] == "current")
            await scenario(gateway, hub)
        finally:
            await hub.stop()
            await gateway.stop()

    asyncio.run(run())


def driver_info(hub: LiveHub) -> dict[str, Any]:
    (info,) = hub.driver_list(EVERYTHING)
    return info


def test_reads_at_start_and_shows_only_reported_values(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario(gateway: FakeGateway, hub: LiveHub) -> None:
        assert reading(hub, 3) == (21.0, "current")
        assert reading(hub, 2) == (False, "current")
        await hub.write(EVERYTHING, 1, True)
        await until(lambda: reading(hub, 2) == (True, "current"))
        assert reading(hub, 1) == (None, "unknown")  # the command address has no status
        gateway.report(LIGHT_STATUS, DPTBinary(0))  # wall switch
        await until(lambda: reading(hub, 2) == (False, "current"))
        gateway.report(LIGHT_STATUS, DPTArray((1, 2)))  # does not fit 1.001
        gateway.report(TEMPERATURE, DPTArray((0x0C, 0x33)))
        await until(lambda: reading(hub, 3) == (21.5, "current"))
        assert reading(hub, 2) == (False, "current")

        driver = hub.driver(1)
        assert isinstance(driver, KnxDriver)
        records = driver.telegrams()
        assert [r.kind for r in records[:4]] == ["read", "response", "read", "response"]
        write = next(r for r in records if r.kind == "write" and r.outgoing)
        assert (write.address, write.value, write.raw, write.source) == (
            LIGHT,
            True,
            "01",
            "1.1.250",
        )
        assert driver.telegrams(records[-1].number) == []

    with_house(scenario, monkeypatch)


def test_nothing_is_sent_after_an_interruption(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario(gateway: FakeGateway, hub: LiveHub) -> None:
        gateway.silent = True
        # On its way when the gateway stops answering: reported as failed.
        with pytest.raises(WriteRefused, match="write_failed"):
            await hub.write(EVERYTHING, 1, True)
        await until(lambda: driver_info(hub)["state"] != "connected")
        assert reading(hub, 2) == (False, "stale")
        with pytest.raises(WriteRefused, match="not_connected"):
            await hub.write(EVERYTHING, 1, True)

        gateway.silent = False
        await until(lambda: reading(hub, 2)[1] == "current")
        await asyncio.sleep(0.3)
        assert gateway.connections == 2
        assert gateway.writes() == []

    with_house(scenario, monkeypatch)


def test_reconnects_after_the_gateway_hangs_up(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario(gateway: FakeGateway, hub: LiveHub) -> None:
        gateway.no_free_tunnel = True
        gateway.hang_up()
        await until(lambda: driver_info(hub)["error"] == "knx_no_free_tunnel")
        gateway.no_free_tunnel = False
        await until(lambda: driver_info(hub)["state"] == "connected")
        assert driver_info(hub)["error"] is None
        await until(lambda: reading(hub, 3) == (21.0, "current"))

    with_house(scenario, monkeypatch)


def test_changed_datapoints_apply_without_reconnecting(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario(gateway: FakeGateway, hub: LiveHub) -> None:
        gateway.values["5/0/1"] = DPTArray((0x80,))
        new = Point(4, 1, spec("5/0/1", "5.001", readable=True))
        hub.update_points(1, [POINTS[1], new])
        await until(lambda: reading(hub, 4) == (50.0, "current"))
        assert reading(hub, 2) == (False, "current")
        with pytest.raises(WriteRefused, match="not_allowed"):
            await hub.write(EVERYTHING, 1, True)
        assert gateway.connections == 1

    with_house(scenario, monkeypatch)


def test_connection_check_explains_problems() -> None:
    async def failure(**settings: object) -> str:
        with pytest.raises(DriverError) as caught:
            await check_connection(settings)
        return str(caught.value)

    async def run() -> None:
        gateway = FakeGateway()
        await gateway.start()
        await check_connection(config(gateway))
        await until(lambda: gateway.client is None)  # the tunnel is free again
        gateway.no_free_tunnel = True
        assert await failure(**config(gateway)) == "knx_no_free_tunnel"
        gateway.silent = True
        assert await failure(**config(gateway)) == "knx_no_answer"
        await gateway.stop()
        assert await failure(mode="tunnel_tcp", host="127.0.0.1", port=1) == "knx_unreachable"
        assert await failure(mode="tunnel_secure", host="127.0.0.1") == "keyring_missing"

    asyncio.run(run())


@pytest.mark.parametrize(
    ("dpt", "value", "payload"),
    [
        ("1.001", True, DPTBinary(1)),
        ("1", False, DPTBinary(0)),
        ("1.008", True, DPTBinary(1)),
        ("1.009", True, DPTBinary(0)),  # open is 0 here
        ("1.019", True, DPTBinary(1)),  # and 1 here
        ("5.001", 100.0, DPTArray((255,))),
        ("5.010", 100.0, DPTArray((100,))),
        ("7.600", 2700.0, DPTArray((0x0A, 0x8C))),
        ("9.001", 21.5, DPTArray((0x0C, 0x33))),
        ("13.010", -5.0, DPTArray((255, 255, 255, 251))),
        ("16.000", "Hallo", DPTArray((72, 97, 108, 108, 111, *[0] * 9))),
    ],
)
def test_datapoint_types_translate_both_ways(
    dpt: str, value: bool | float | str, payload: DPTArray | DPTBinary
) -> None:
    codec = codec_for(dpt)
    assert codec
    assert codec.encode(value) == payload
    assert codec.decode(payload) == value


def test_datapoint_type_limits() -> None:
    for unsupported in ("", "x", "1.x", "-1", "999.001", "3.007"):
        assert codec_for(unsupported) is None
    percent, trigger = codec_for("5.001"), codec_for("1.017")
    assert percent and trigger
    assert (percent.value_type, percent.unit) == (ValueType.PERCENT, "%")
    assert trigger.decode(DPTBinary(0)) is True
    for payload in (DPTBinary(1), DPTArray((1, 2))):
        with pytest.raises(ValueError, match="fit"):
            percent.decode(payload)
    temperature = codec_for("9.001")
    assert temperature
    with pytest.raises(DriverError):
        temperature.encode(-1000.0)


@pytest.mark.parametrize(
    ("dpt", "value", "raw"),
    [
        ("232.600", "#ff8000", (0xFF, 0x80, 0x00)),
        ("251.600", "#ff800040", (0xFF, 0x80, 0x00, 0x40, 0x00, 0x0F)),
        ("7.600", 2700.0, (0x0A, 0x8C)),
        ("17.001", 5, (4,)),
        ("18.001", 5, (4,)),  # recalls, never stores
        ("20.102", "economy", (3,)),
    ],
)
def test_colors_scenes_and_modes(dpt: str, value: Value, raw: tuple[int, ...]) -> None:
    codec = codec_for(dpt)
    assert codec
    assert check_value(codec.value_type, value) == value
    assert codec.encode(value) == DPTArray(raw)
    assert codec.decode(DPTArray(raw)) == value


def test_a_part_of_a_color_is_no_color() -> None:
    codec = codec_for("251.600")
    assert codec
    with pytest.raises(ValueError, match="part"):
        codec.decode(DPTArray((1, 2, 3, 4, 0, 0b1110)))


def test_group_addresses_are_normalized() -> None:
    assert normalize_address(" 1/2/3 ") == "1/2/3"
    assert normalize_address("1/515") == "1/2/3"
    for bad in ("", "1/2/3/4", "0/0/0", "99/1/1", "1.2.3", "x" * 30):
        with pytest.raises(ValueError, match="invalid_address"):
            normalize_address(bad)


def test_secrets_are_encrypted_and_bound_to_the_key(settings: Settings, tmp_path: Path) -> None:
    settings.data_dir.mkdir()
    box = load_secret_box(settings)
    sealed = box.seal({"password": "geheim"})
    assert "geheim" not in sealed
    assert load_secret_box(settings).open(sealed) == {"password": "geheim"}
    assert os.stat(settings.data_dir / "secret.key").st_mode & 0o077 == 0
    with pytest.raises(SecretsUnreadable):
        SecretBox("x" * 40).open(sealed)
    with pytest.raises(ValueError, match="32"):
        load_secret_box(Settings(tmp_path, tmp_path, secret_key="kurz"))


# Through the API


@pytest.fixture
def gateway(admin: TestClient) -> Iterator[FakeGateway]:
    fake = FakeGateway()
    portal = admin.portal
    assert portal
    portal.call(fake.start)
    yield fake
    portal.call(fake.stop)


def wait_for(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_setting_up_knx_in_the_browser(
    admin: TestClient, app: FastAPI, gateway: FakeGateway
) -> None:
    body = {"mode": "tunnel_udp", "host": "127.0.0.1", "port": gateway.port}
    assert admin.get("/api/admin/knx").json()["settings"] is None
    assert admin.post("/api/admin/knx/datapoints", json={}).status_code == 422
    assert admin.post("/api/admin/knx/test", json=body).status_code == 204
    saved = admin.put("/api/admin/knx", json=body)
    assert saved.status_code == 200
    assert saved.json()["enabled"] is True
    # The test pauses the running connection, which may hold the only tunnel.
    assert admin.post("/api/admin/knx/test", json=body).status_code == 204
    wait_for(lambda: gateway.connections == 4)

    gateway.values[LIGHT_STATUS] = DPTBinary(1)
    point = {
        "name": "Licht",
        "address": LIGHT_STATUS,
        "dpt": "1.001",
        "readable": True,
        "writable": False,
    }
    created = admin.post("/api/admin/knx/datapoints", json=point)
    assert created.status_code == 201
    path = f"/api/admin/knx/datapoints/{created.json()['id']}"
    telegrams = "/api/admin/knx/telegrams"
    wait_for(lambda: any(t["kind"] == "response" for t in admin.get(telegrams).json()))
    assert admin.get(telegrams).json()[-1]["value"] is True

    def refused(changes: dict[str, object]) -> str:
        response = admin.post("/api/admin/knx/datapoints", json={**point, **changes})
        assert response.status_code in (409, 422)
        return str(response.json()["detail"])

    assert refused({}) == "address_in_use"
    assert refused({"address": "x"}) == "invalid_address"
    assert refused({"address": "1/1/9", "dpt": "3.007"}) == "dpt_unsupported"
    assert refused({"address": "1/1/9", "readable": False}) == "datapoint_unused"
    assert admin.put(path, json={**point, "name": "Lampe"}).json()["name"] == "Lampe"
    assert admin.delete(path).status_code == 204
    assert admin.get("/api/admin/knx/datapoints").json() == []

    assert admin.request("DELETE", "/api/admin/knx").json()["enabled"] is False
    wait_for(lambda: gateway.client is None)


def test_bad_settings_are_refused(admin: TestClient) -> None:
    def refusal(**body: object) -> str:
        response = admin.put("/api/admin/knx", json=body)
        assert response.status_code == 422
        return str(response.json()["detail"])

    assert refusal(mode="tunnel_udp") == "knx_host_missing"
    assert refusal(mode="tunnel_udp", host="a b") == "knx_unknown_host"
    assert refusal(mode="routing", multicast_group="10.0.0.1") == "knx_multicast_invalid"
    assert refusal(mode="tunnel_secure", host="10.0.0.2") == "keyring_missing"
    garbage = base64.b64encode(b"<nonsense").decode()
    secure = {"mode": "tunnel_secure", "host": "10.0.0.2", "keyring_password": "x"}
    assert refusal(**secure, keyring=garbage) == "keyring_unreadable"
    assert refusal(**secure, keyring="%%%") == "keyring_unreadable"
    assert admin.get("/api/admin/knx").json()["settings"] is None


def test_key_files_never_come_back(
    admin: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.api.knx.load_keyring", lambda content, password: None)
    body = {
        "mode": "tunnel_secure",
        "host": "127.0.0.1",
        "port": 1,
        "keyring": base64.b64encode(b"keyring-content").decode(),
        "keyring_password": "sehr geheim",
    }
    saved = admin.put("/api/admin/knx", json=body)
    assert saved.json()["has_keyring"] is True
    for text in (saved.text, admin.get("/api/admin/knx").text):
        assert body["keyring"] not in text
        assert "sehr geheim" not in text
    with DbSession(app.state.engine) as db:
        instance = find_driver(db, "knx")
        assert instance
        assert instance.secrets
        assert "geheim" not in instance.secrets + str(instance.config)
    # Changing another setting keeps the stored file.
    change = {"mode": "tunnel_secure", "host": "127.0.0.2", "port": 1}
    assert admin.put("/api/admin/knx", json=change).json()["has_keyring"] is True


def test_only_admins_reach_the_knx_setup(make_client: MakeClient) -> None:
    stranger = make_client()
    for method, path in (
        ("GET", ""),
        ("PUT", ""),
        ("DELETE", ""),
        ("POST", "/test"),
        ("POST", "/search"),
        ("GET", "/telegrams"),
        ("GET", "/datapoints"),
        ("POST", "/datapoints"),
        ("PUT", "/datapoints/1"),
        ("DELETE", "/datapoints/1"),
    ):
        assert stranger.request(method, f"/api/admin/knx{path}").status_code == 401
