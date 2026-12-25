"""Inverters and meters over Modbus TCP."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.drivers import modbus, modbus_client
from app.drivers.base import DatapointSpec, ValueType
from app.drivers.modbus import blocks_of
from app.drivers.modbus_codec import decode, scaled

from .fake_modbus import Modbus, f32, smart_meter, verto, words
from .test_mqtt import reported

type Json = dict[str, Any]

PATH = "/api/admin/modbus"


@pytest.mark.parametrize(
    ("raw", "kind", "swapped", "value"),
    [
        ("fffe", "int16", False, -2),
        ("fffe", "uint16", False, 65534),
        ("00010000", "uint32", False, 65536),
        ("00000001", "uint32", True, 65536),
        ("43668000", "float32", False, 230.5),
        ("80004366", "float32", True, 230.5),
        ("7fc00000", "float32", False, None),
        ("7f800000", "float32", False, None),
        ("00000000000f4240", "uint64", False, 1_000_000),
    ],
)
def test_decodes_registers(raw: str, kind: str, swapped: bool, value: float | None) -> None:
    assert decode(bytes.fromhex(raw), kind, swapped) == value


def test_a_factor_leaves_no_crumbs() -> None:
    assert scaled(1234, 0.001) == 1.234
    assert scaled(3, 0.1) == 0.3
    assert scaled(1e300, 1e300) is None


def point(register: int, unit: int = 1, kind: str = "float32") -> DatapointSpec:
    options = {"unit": unit, "function": 3, "register": register, "type": kind}
    return DatapointSpec(f"{unit}/{register}", "", ValueType.NUMBER, options=options)


def test_asks_for_neighbours_at_once() -> None:
    points = [point(at) for at in (100, 0, 10, 130, 131)] + [point(12, unit=2)]
    blocks = [[item.address for item in block] for block in blocks_of(points)]
    assert blocks == [["1/0", "1/10"], ["1/100", "1/130", "1/131"], ["2/12"]]
    # Never more than one question may ask for.
    assert len(blocks_of([point(at) for at in range(0, 200, 2)])) == 2


@pytest.fixture
def server(admin: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[Json]:
    monkeypatch.setattr(modbus, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(modbus, "RETRY_SECONDS", (0.1,))
    monkeypatch.setattr(modbus_client, "TIMEOUT", 0.3)
    fake = Modbus()
    assert admin.portal
    port = admin.portal.call(fake.start)
    yield {"fake": fake, "port": port}
    admin.portal.call(fake.stop)


def device(server: Json, kind: str = "sunspec", unit: int = 1, **more: Any) -> Json:
    base = {"name": "Dach", "kind": kind, "host": "127.0.0.1", "port": server["port"]}
    return {**base, "unit": unit, **more}


def add(admin: TestClient, body: Json) -> str:
    response = admin.post(f"{PATH}/connections", json=body)
    assert response.status_code == 201, response.text
    key: str = admin.get(PATH).json()[-1]["id"]
    return key


def search(admin: TestClient) -> dict[str, Json]:
    response = admin.post(f"{PATH}/search")
    assert response.status_code == 200, response.text
    return {item["name"]: item for item in response.json()}


def take(admin: TestClient, *names: str) -> dict[str, int]:
    found = search(admin)
    chosen = [{"key": found[name]["key"], "name": name} for name in names]
    response = admin.post(f"{PATH}/devices", json=chosen)
    assert response.status_code == 201, response.text
    return {item["name"]: item["slots"]["value"] for item in response.json()}


FRONIUS = {
    "inverter_power": 5200,
    "inverter_energy": 4321,
    "pv_power": 4500,
    "string_power:1": 3000,
    "string_power:2": 1500,
    "string_power:3": 0,
    "battery_level": 65,
    "battery_power": 900,
    "meter_power": -1200,
    "meter_import": 1250.5,
    "meter_export": 2500,
    "house_power": 4000,
}


@pytest.mark.parametrize("floating", [False, True])
def test_reads_inverter_battery_and_smart_meter(
    admin: TestClient, server: Json, floating: bool
) -> None:
    server["fake"].units |= {1: verto(floating), 200: smart_meter(floating=floating)}
    add(admin, device(server))
    assert search(admin).keys() == FRONIUS.keys()
    points = take(admin, *FRONIUS)
    for name, value in FRONIUS.items():
        reported(admin, points[name], value)
    assert all(item["known"] for item in search(admin).values())


def test_the_battery_is_found_without_names_and_missing_without_battery(
    admin: TestClient, server: Json
) -> None:
    server["fake"].units[1] = verto(names=[""] * 5)
    add(admin, device(server))
    point_id = take(admin, "battery_power")["battery_power"]
    reported(admin, point_id, 900)
    server["fake"].units[1] = verto(names=[""] * 5, level=None)
    found = search(admin)
    assert "battery_power" not in found
    assert "string_power:5" in found


def test_follows_when_the_inverter_changes_its_list(admin: TestClient, server: Json) -> None:
    add(admin, device(server))
    points = take(admin, "inverter_power", "meter_power")
    reported(admin, points["inverter_power"], 5200)
    server["fake"].units[1] = verto(floating=True)
    server["fake"].units[200] = smart_meter(700)
    reported(admin, points["meter_power"], 700)
    reported(admin, points["inverter_power"], 5200)


def test_a_sleeping_inverter_does_not_silence_the_meter(admin: TestClient, server: Json) -> None:
    add(admin, device(server))
    points = take(admin, "inverter_power", "meter_power", "house_power")
    reported(admin, points["house_power"], 4000)
    inverter = server["fake"].units.pop(1)
    reported(admin, points["inverter_power"], 5200, "stale")
    reported(admin, points["house_power"], 4000, "stale")
    reported(admin, points["meter_power"], -1200)
    (status,) = admin.get(PATH).json()
    assert (status["connected"], status["problem"]) == (True, "modbus_unit")
    server["fake"].units[1] = inverter
    reported(admin, points["inverter_power"], 5200)


def test_further_meters(admin: TestClient, server: Json) -> None:
    server["fake"].units[201] = smart_meter(800)
    add(admin, device(server))
    points = take(admin, "meter_power:201")
    reported(admin, points["meter_power:201"], 800)


def test_reads_an_analyser(admin: TestClient, server: Json) -> None:
    add(admin, device(server, "janitza", 2, name="Hauptzähler"))
    found = search(admin)
    assert {name for name in found if name.startswith("group")} == {
        f"group_{part}{end}" for part in ("power", "import", "export") for end in ("", ":1.1")
    }
    values = {
        "group_power": 2750,
        "group_import": 9876.5,
        "group_export": 1,
        "voltage:1": 230.5,
        "current:1": 4,
        "group_power:1.1": 460,
        "group_import:1.1": 55,
    }
    points = take(admin, *values)
    for name, value in values.items():
        reported(admin, points[name], value)
    assert found["group_import"]["kind"] == "meter"
    assert found["group_power"]["area"] == "Hauptzähler"


def test_an_analyser_with_another_list_offers_nothing(admin: TestClient, server: Json) -> None:
    server["fake"].units[2] = dict.fromkeys(range(19000, 19120), 0)
    response = admin.post(f"{PATH}/test", json=device(server, "janitza", 2))
    assert (response.status_code, response.json()["detail"]) == (409, "modbus_no_janitza")


def test_the_connection_test_explains_problems(admin: TestClient, server: Json) -> None:
    def outcome(**more: Any) -> tuple[int, Any]:
        response = admin.post(f"{PATH}/test", json=device(server, **more))
        body = response.json()
        return response.status_code, body["detail"] if response.status_code != 200 else body

    assert outcome() == (200, len(FRONIUS))
    assert outcome(kind="other", unit=77) == (200, 0)
    assert outcome(unit=77) == (409, "modbus_unit")
    assert outcome(unit=2) == (409, "modbus_no_sunspec")
    assert outcome(host="http://a") == (422, "modbus_host_invalid")
    assert outcome(port=1) == (409, "modbus_unreachable")
    server["fake"].silent = True
    assert outcome() == (409, "modbus_no_answer")


def register(key: str, number: int, **more: Any) -> Json:
    base = {"name": "L1", "device": key, "unit": 2, "register_number": number, "type": "float32"}
    return {**base, "measure": "V", **more}


def test_registers_by_hand(admin: TestClient, server: Json) -> None:
    key = add(admin, device(server, "other", 2))

    def store(body: Json, status: int = 201) -> Json:
        response = admin.post(f"{PATH}/registers", json=body)
        assert response.status_code == status, response.text
        answer: Json = response.json()
        return answer

    first = store(register(key, 19000))
    reported(admin, first["id"], 230.5)
    # One that does not exist must not take its neighbour along.
    missing = store(register(key, 19130))
    near = store(register(key, 19118))
    reported(admin, near["id"], 0)
    reported(admin, missing["id"], None, "unknown")
    assert store(register(key, 19000), 409)["detail"] == "address_in_use"
    assert store(register(key, 65535), 422)["detail"] == "modbus_register_invalid"
    assert store(register("nothing", 1), 404)["detail"] == "not_found"

    path = f"{PATH}/registers/{first['id']}"
    changed = admin.put(path, json=register(key, 19000, factor=0.001, measure="kV"))
    assert changed.status_code == 200
    reported(admin, first["id"], 0.2305)
    assert admin.delete(path).status_code == 204
    assert [item["id"] for item in admin.get(f"{PATH}/registers").json()] == [
        missing["id"],
        near["id"],
    ]


def test_a_device_in_use_stays(admin: TestClient, server: Json) -> None:
    key = add(admin, device(server))
    take(admin, "pv_power")
    path = f"{PATH}/connections/{key}"
    assert admin.delete(path).json()["detail"] == "modbus_in_use"
    assert admin.put(path, json=device(server, unit=3)).json()["detail"] == "modbus_in_use"
    assert admin.put(path, json=device(server, name="Garage")).status_code == 204
    other = add(admin, device(server, "other", 2))
    admin.post(f"{PATH}/registers", json=register(other, 19000))
    assert admin.delete(f"{PATH}/connections/{other}").status_code == 204
    assert admin.get(f"{PATH}/registers").json() == []
    assert [item["name"] for item in admin.get(PATH).json()] == ["Garage"]


def test_the_connection_comes_back(admin: TestClient, server: Json) -> None:
    fake = server["fake"]
    add(admin, device(server))
    point_id = take(admin, "pv_power")["pv_power"]
    reported(admin, point_id, 4500)
    fake.silent = True
    reported(admin, point_id, 4500, "stale")
    (status,) = admin.get(PATH).json()
    assert (status["connected"], status["problem"]) == (False, "modbus_no_answer")
    fake.silent = False
    reported(admin, point_id, 4500)
    assert admin.portal
    admin.portal.call(fake.stop)
    reported(admin, point_id, 4500, "stale")
    admin.portal.call(fake.start, server["port"])
    reported(admin, point_id, 4500)


def test_two_devices_share_a_gateway(admin: TestClient, server: Json) -> None:
    add(admin, device(server))
    add(admin, device(server, "janitza", 2))
    points = take(admin, "pv_power", "group_power")
    reported(admin, points["pv_power"], 4500)
    reported(admin, points["group_power"], 2750)
    server["fake"].units[2] |= dict(enumerate(words(f32(float("nan"))), 19026))
    reported(admin, points["group_power"], None, "unknown")


def test_only_for_admins(admin: TestClient) -> None:
    admin.cookies.clear()
    for method, path in (("GET", ""), ("POST", "/search"), ("GET", "/registers")):
        assert admin.request(method, PATH + path).status_code == 401
