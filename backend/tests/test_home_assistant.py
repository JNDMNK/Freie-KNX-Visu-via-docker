"""Devices from Home Assistant."""

import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.home_assistant import parse_url
from app.drivers import home_assistant
from app.drivers.base import DatapointSpec, ValueType
from app.drivers.home_assistant_codec import command, read
from app.home_assistant_devices import find_devices

from .fake_home_assistant import TOKEN, HomeAssistant
from .test_live import LIVE, until
from .test_mqtt import reported
from .test_views import write

type Json = dict[str, Any]

PATH = "/api/admin/home-assistant"
NUMBER, PERCENT, SWITCH = ValueType.NUMBER, ValueType.PERCENT, ValueType.SWITCH


def spec(part: str, value_type: ValueType) -> DatapointSpec:
    return DatapointSpec("a", "A", value_type, options={"entity": "x.y", "part": part})


@pytest.mark.parametrize(
    ("part", "value_type", "state", "attributes", "value"),
    [
        ("state", SWITCH, "on", {}, True),
        ("state", SWITCH, "unknown", {}, None),
        ("state", ValueType.OPEN_CLOSED, "off", {}, False),
        ("state", NUMBER, "21.5", {}, 21.5),
        ("state", NUMBER, "unknown", {}, None),
        ("state", ValueType.TEXT, "eco", {}, "eco"),
        ("brightness", PERCENT, "on", {"brightness": 128}, 50.0),
        ("brightness", PERCENT, "on", {"brightness": 1}, 1.0),
        ("brightness", PERCENT, "off", {"brightness": None}, 0.0),
        ("brightness", PERCENT, "on", {"brightness": None}, None),
        ("color", ValueType.COLOR, "on", {"rgb_color": [255, 64, 0]}, "#ff4000"),
        ("color_temperature", ValueType.KELVIN, "off", {"color_temp_kelvin": None}, None),
        ("position", PERCENT, "open", {"current_position": 70}, 30.0),
        ("position", PERCENT, "closed", {}, 100.0),
        ("position", PERCENT, "opening", {}, None),
        ("position", PERCENT, "open", {"current_position": None}, None),
        ("tilt", PERCENT, "open", {"current_tilt_position": 100}, 0.0),
        ("setpoint", NUMBER, "heat", {"temperature": 21}, 21.0),
        ("heating", SWITCH, "heat", {"hvac_action": "idle"}, False),
    ],
)
def test_reads_states(
    part: str, value_type: ValueType, state: str, attributes: Json, value: object
) -> None:
    point = spec(part, value_type)
    assert read(point, {"state": state, "attributes": attributes}) == value


@pytest.mark.parametrize("state", ["warm", "nan", "inf"])
def test_refuses_what_does_not_fit(state: str) -> None:
    with pytest.raises(ValueError):
        read(spec("state", NUMBER), {"state": state, "attributes": {}})


@pytest.mark.parametrize(
    ("part", "value_type", "value", "order"),
    [
        ("switch", SWITCH, False, ("turn_off", {})),
        ("brightness", PERCENT, 0.0, ("turn_off", {})),
        ("brightness", PERCENT, 0.4, ("turn_on", {"brightness_pct": 1})),
        ("color", ValueType.COLOR, "#ff4000", ("turn_on", {"rgb_color": [255, 64, 0]})),
        ("color_temperature", ValueType.KELVIN, 2700.0, ("turn_on", {"color_temp_kelvin": 2700})),
        ("move", ValueType.UP_DOWN, True, ("close_cover", {})),
        ("position", PERCENT, 30.0, ("set_cover_position", {"position": 70})),
        ("setpoint", NUMBER, 21.5, ("set_temperature", {"temperature": 21.5})),
        ("press", ValueType.TRIGGER, True, ("press", {})),
    ],
)
def test_writes_services(
    part: str, value_type: ValueType, value: Any, order: tuple[str, Json]
) -> None:
    assert command(spec(part, value_type), value) == order


def entity(name: str, state: str = "on", **attributes: Any) -> Json:
    return {"entity_id": name, "state": state, "attributes": attributes}


@pytest.mark.parametrize(
    ("found", "kind", "slots"),
    [
        (entity("light.a", supported_color_modes=["onoff"]), "light", "switch switch_status"),
        (
            entity("cover.a", supported_features=3),
            "blind",
            "move position_status",
        ),
        (
            entity("cover.a", supported_features=240, current_tilt_position=60),
            "blind",
            "slat slat_status",
        ),
        (
            entity("climate.a", "heat", supported_features=385, hvac_action="idle"),
            "heating",
            "value setpoint setpoint_status heating_status",
        ),
        (entity("climate.a", "heat_cool", supported_features=2), "heating", "value"),
        (entity("binary_sensor.a", device_class="window"), "window", "value"),
        (entity("sensor.a", "5", device_class="energy", state_class="total"), "meter", "value"),
        (entity("sensor.a", "eco"), "value", "value"),
        (entity("scene.a"), "button", "press"),
        (entity("input_button.a"), "button", "press"),
    ],
)
def test_knows_the_kinds_of_devices(found: Json, kind: str, slots: str) -> None:
    (device,) = find_devices([found], [], [], [])
    assert (device.kind, " ".join(device.slots)) == (kind, slots)


def test_leaves_out_what_is_no_device() -> None:
    states = [
        entity("lock.haustuer", "locked"),
        entity("sensor.start", "2026-01-01T00:00:00+00:00", device_class="timestamp"),
        entity("switch.versteckt"),
        entity("switch.einstellung"),
        entity("switch." + "a" * 200),
    ]
    entries = [
        {"entity_id": "switch.versteckt", "hidden_by": "user"},
        {"entity_id": "switch.einstellung", "entity_category": "config"},
    ]
    assert find_devices(states, entries, [], []) == []


@pytest.mark.parametrize(
    ("text", "host", "port", "tls"),
    [
        ("192.168.1.50", "192.168.1.50", 8123, False),
        (" http://192.168.1.50:8123/lovelace/0 ", "192.168.1.50", 8123, False),
        ("https://ha.example.com", "ha.example.com", 443, True),
        ("http://[fd00::5]:8123", "fd00::5", 8123, False),
    ],
)
def test_understands_addresses(text: str, host: str, port: int, tls: bool) -> None:
    assert parse_url(text) == {"host": host, "port": port, "tls": tls}


@pytest.mark.parametrize(
    "text", ["", "ftp://a", "http://a:b@c", "http://a:99999", "http://a b", "http://[x", "a:0"]
)
def test_refuses_addresses(text: str) -> None:
    with pytest.raises(HTTPException, match="ha_address_invalid"):
        parse_url(text)


@pytest.fixture
def home(admin: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[HomeAssistant]:
    monkeypatch.setattr(home_assistant, "RETRY_SECONDS", (0.2,))
    home = HomeAssistant()
    assert admin.portal
    admin.portal.call(home.start)
    yield home
    admin.portal.call(home.stop)


def settings(home: HomeAssistant, **more: Any) -> Json:
    return {"url": f"http://127.0.0.1:{home.port}", "token": TOKEN, **more}


@pytest.fixture
def connected(admin: TestClient, home: HomeAssistant) -> TestClient:
    response = admin.put(PATH, json=settings(home))
    assert response.status_code == 200, response.text
    return admin


def take(admin: TestClient, name: str) -> dict[str, int]:
    found = {device["name"]: device for device in admin.post(f"{PATH}/search").json()}
    chosen = [{"key": found[name]["key"], "name": name}]
    response = admin.post(f"{PATH}/devices", json=chosen)
    assert response.status_code == 201, response.text
    slots: dict[str, int] = response.json()[0]["slots"]
    return slots


def test_the_connection_test_explains_problems(admin: TestClient, home: HomeAssistant) -> None:
    def outcome(**more: Any) -> tuple[int, str]:
        response = admin.post(f"{PATH}/test", json=settings(home, **more))
        return response.status_code, "" if response.status_code == 204 else response.json()[
            "detail"
        ]

    assert outcome() == (204, "")
    assert outcome(token=f" {TOKEN[:5]}\n{TOKEN[5:]} ") == (204, "")
    assert outcome(token="falsch") == (409, "ha_token")
    assert outcome(token="") == (422, "ha_token_missing")
    assert outcome(url="http://127.0.0.1:1") == (409, "ha_unreachable")
    assert outcome(url=f"https://127.0.0.1:{home.port}")[0] == 409


def test_the_token_stays_here(connected: TestClient, home: HomeAssistant) -> None:
    answer = connected.get(PATH)
    assert answer.json() == {
        "enabled": True,
        "url": f"http://127.0.0.1:{home.port}",
        "has_token": True,
    }
    kept = {"url": answer.json()["url"]}
    assert connected.put(PATH, json=kept).status_code == 200
    assert connected.post(f"{PATH}/test", json=kept).status_code == 204
    for url in ("http://example.com:8123", kept["url"].replace("http:", "https:")):
        other = connected.post(f"{PATH}/test", json={"url": url})
        assert (other.status_code, other.json()["detail"]) == (422, "ha_token_again")


def test_offers_devices_with_their_rooms(connected: TestClient) -> None:
    found = connected.post(f"{PATH}/search").json()
    assert {device["name"]: device["area"] for device in found} == {
        "Balkon": "Außen",
        "Funksteckdose": None,
        "Gute Nacht": None,
        "Markise": None,
        "Stehlampe": "Küche",
    }
    # Home Assistant only guesses its status, so there is none.
    assert next(d for d in found if d["name"] == "Funksteckdose")["slots"] == ["switch"]
    take(connected, "Balkon")
    again = connected.post(f"{PATH}/search").json()
    assert [device["name"] for device in again if device["known"]] == ["Balkon"]


def test_a_lamp_works(connected: TestClient, home: HomeAssistant) -> None:
    slots = take(connected, "Stehlampe")
    with connected.websocket_connect(LIVE) as socket:
        reported(connected, slots["brightness_status"], 0.0)
        assert write(socket, slots["brightness"], 40) is None
        reported(connected, slots["switch_status"], True)
        reported(connected, slots["brightness_status"], 40.0)
        reported(connected, slots["color_temperature_status"], 2700.0)
        assert write(socket, slots["color"], "#ff0000") is None
        reported(connected, slots["color_status"], "#ff0000")
        # This color has no color temperature. The old one would be wrong.
        reported(connected, slots["color_temperature_status"], None, "unknown")
        assert write(socket, slots["brightness"], 13) == "write_failed"
    assert home.calls[0] == ("turn_on", {"brightness_pct": 40}, "light.stehlampe")


def test_a_slow_command_arrived(
    connected: TestClient, home: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scripts and blinds answer when they are done, which can take minutes."""
    monkeypatch.setattr(home_assistant, "WRITE_TIMEOUT", 0.4)
    slots = take(connected, "Gute Nacht")
    home.answers = False
    with connected.websocket_connect(LIVE) as socket:
        until(socket, lambda m: any(d["state"] == "connected" for d in m.get("drivers", [])))
        assert write(socket, slots["press"], True) is None
    assert home.calls == [("turn_on", {}, "script.nacht")]


def test_says_when_it_is_unclear_whether_a_command_arrived(
    connected: TestClient, home: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(home_assistant, "WRITE_TIMEOUT", 0.3)
    slots = take(connected, "Stehlampe")
    with connected.websocket_connect(LIVE) as socket:
        reported(connected, slots["switch_status"], False)
        home.hangs = True
        assert write(socket, slots["switch"], True) == "write_unclear"
        reported(connected, slots["switch_status"], False, "stale")
        home.hangs = False
        reported(connected, slots["switch_status"], False)
    assert home.calls == []


def test_a_device_that_is_gone_is_not_certain(connected: TestClient, home: HomeAssistant) -> None:
    slots = take(connected, "Markise")
    portal = connected.portal
    assert portal
    with connected.websocket_connect(LIVE) as socket:
        reported(connected, slots["position_status"], 30.0)
        portal.call(home.change, "cover.markise", "unavailable")
        reported(connected, slots["position_status"], 30.0, "stale")
        assert write(socket, slots["position"], 50) == "device_offline"
        portal.call(home.change, "cover.markise", "open")
        reported(connected, slots["position_status"], 30.0)
        portal.call(home.change, "cover.markise", None)
        reported(connected, slots["position_status"], 30.0, "stale")
        assert write(socket, slots["position"], 50) == "device_offline"
    assert home.calls == []


def test_nothing_is_sent_later(connected: TestClient, home: HomeAssistant) -> None:
    slots, port, portal = take(connected, "Stehlampe"), home.port, connected.portal
    assert portal
    with connected.websocket_connect(LIVE) as socket:
        reported(connected, slots["switch_status"], False)
        portal.call(home.stop)
        reported(connected, slots["switch_status"], False, "stale")
        assert write(socket, slots["switch"], True) == "not_connected"
        portal.call(home.start, port)
        reported(connected, slots["switch_status"], False)
    assert home.calls == []


def test_does_not_try_a_wrong_token_again_and_again(admin: TestClient, home: HomeAssistant) -> None:
    """Home Assistant would block the address."""
    assert admin.put(PATH, json=settings(home, token="x")).status_code == 200
    with admin.websocket_connect(LIVE) as socket:
        until(socket, lambda m: any(d["error"] == "ha_token" for d in m.get("drivers", [])))
        time.sleep(0.6)
    assert home.logins == 1


def test_only_for_admins(client: TestClient) -> None:
    for method, path in (("GET", ""), ("PUT", ""), ("POST", "/search"), ("POST", "/devices")):
        assert client.request(method, f"{PATH}{path}").status_code == 401
