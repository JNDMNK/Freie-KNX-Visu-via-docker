"""Devices behind an MQTT broker."""

import json
import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.drivers import mqtt
from app.drivers.base import DatapointSpec, ValueType
from app.drivers.mqtt_codec import decode, encode
from app.mqtt_discovery import find_devices

from .fake_broker import DISCOVERY, PASSWORD, USER, Broker
from .test_live import LIVE, until
from .test_views import write

type Json = dict[str, Any]


def spec(value_type: ValueType, **options: Any) -> DatapointSpec:
    return DatapointSpec("a", "A", value_type, options={"topic": "t", **options})


@pytest.mark.parametrize(
    ("point", "message", "value"),
    [
        (spec(ValueType.SWITCH), b"on", True),
        (spec(ValueType.SWITCH, path="state"), b'{"state": "OFF"}', False),
        (
            spec(ValueType.SWITCH, path="contact", on="false", off="true"),
            b'{"contact": false}',
            True,
        ),
        (spec(ValueType.SWITCH), b"whatever", None),
        (spec(ValueType.SWITCH, path="state"), b'{"other": 1}', None),
        (spec(ValueType.PERCENT, path="a.b", low=0, high=254), b'{"a": {"b": 127}}', 50.0),
        (spec(ValueType.PERCENT, low=100, high=0), b"70", 30.0),
        (spec(ValueType.PERCENT), b"250", 100.0),
        (spec(ValueType.NUMBER, path="0.x"), b'[{"x": "21.5"}]', 21.5),
        (spec(ValueType.KELVIN, mired=True), b"250", 4000.0),
        (spec(ValueType.TEXT), "Grüße".encode(), "Grüße"),
    ],
)
def test_reads_messages(point: DatapointSpec, message: bytes, value: object) -> None:
    assert decode(point, message) == value


@pytest.mark.parametrize(
    ("point", "message"),
    [
        (spec(ValueType.NUMBER), b"unavailable"),
        (spec(ValueType.NUMBER), b"nan"),
        (spec(ValueType.NUMBER, path="x"), b'{"x": null}'),
        (spec(ValueType.NUMBER, path="x"), b"no json"),
        (spec(ValueType.NUMBER, path="x"), b'{"x": true}'),
        (spec(ValueType.KELVIN, mired=True), b"0"),
        (spec(ValueType.TEXT), b"\xff\xfe"),
    ],
)
def test_refuses_what_does_not_fit(point: DatapointSpec, message: bytes) -> None:
    with pytest.raises(ValueError):
        decode(point, message)


@pytest.mark.parametrize(
    ("point", "value", "message"),
    [
        (spec(ValueType.SWITCH), True, "ON"),
        (spec(ValueType.SWITCH, path="state"), False, '{"state": "OFF"}'),
        (spec(ValueType.SWITCH, path="on", on="true", off="false"), True, '{"on": true}'),
        (spec(ValueType.TRIGGER, on="STOP"), True, "STOP"),
        (spec(ValueType.PERCENT, path="a.b", low=0, high=254), 50.0, '{"a": {"b": 127}}'),
        (spec(ValueType.PERCENT, low=100, high=0), 30.0, "70"),
        (spec(ValueType.NUMBER), 21.5, "21.5"),
        (spec(ValueType.KELVIN, path="color_temp", mired=True), 4000.0, '{"color_temp": 250}'),
    ],
)
def test_writes_messages(point: DatapointSpec, value: Any, message: str) -> None:
    assert encode(point, value).decode() == message


def found(topic: str, config: Json) -> Any:
    devices = find_devices({topic: json.dumps(config).encode()})
    return devices[0] if devices else None


def test_finds_devices_that_announce_themselves() -> None:
    devices = find_devices({key: json.dumps(value).encode() for key, value in DISCOVERY.items()})
    assert [(device.name, device.kind) for device in devices] == [
        ("Balkon Temperatur", "temperature"),
        ("Balkontür Tür", "window"),
        ("Leselampe", "light"),
        ("Markise", "blind"),
    ]
    lamp, awning = devices[2].slots, devices[3].slots
    assert set(lamp) == {
        f"{slot}{end}"
        for slot in ("switch", "brightness", "color_temperature")
        for end in ("", "_status")
    }
    assert set(awning) == {"move", "stop", "position", "position_status"}
    # The app counts closed as 100 percent.
    assert encode(awning["position"], 100.0) == b'{"position": 0}'
    assert len({point.address for device in devices for point in device.slots.values()}) == 12


def test_understands_the_short_form() -> None:
    device = found(
        "homeassistant/switch/x/config",
        {
            "~": "tele/plug",
            "cmd_t": "~/cmd",
            "stat_t": "~/state",
            "val_tpl": "{{ value_json['POWER'] }}",
            "avty_t": "~/LWT",
            "pl_avail": "Online",
            "pl_not_avail": "Offline",
            "name": "Steckdose",
            "uniq_id": "x",
        },
    )
    assert device.slots["switch"].options["topic"] == "tele/plug/cmd"
    status = device.slots["switch_status"].options
    assert (status["topic"], status["path"]) == ("tele/plug/state", "POWER")
    assert status["availability"][0] == {
        "topic": "tele/plug/LWT",
        "path": "",
        "on": "Online",
        "off": "Offline",
    }


def test_understands_a_whole_device_in_one_message() -> None:
    device = found(
        "homeassistant/device/x/config",
        {
            "dev": {"name": "Keller", "sa": "Untergeschoss"},
            "o": {"name": "x"},
            "stat_t": "keller/state",
            "cmps": {
                "h": {
                    "p": "sensor",
                    "dev_cla": "humidity",
                    "unit_of_meas": "%",
                    "val_tpl": "{{ value_json.h | round(1) }}",
                    "uniq_id": "k_h",
                }
            },
        },
    )
    assert (device.name, device.kind, device.area) == ("Keller", "humidity", "Untergeschoss")


@pytest.mark.parametrize(
    "change",
    [
        {"value_template": "{{ 'ON' if value_json.x > 5 else 'OFF' }}"},
        {"value_template": "{{ value_json.x * 2 }}"},
        {"state_topic": "all/#"},
        {"device": "text"},
        {"entity_category": "config"},
    ],
)
def test_leaves_out_what_it_does_not_understand(change: Json) -> None:
    plain = {"state_topic": "a/b", "name": "A", "unique_id": "a", "device_class": "temperature"}
    assert found("homeassistant/sensor/a/config", plain)
    assert found("homeassistant/sensor/a/config", plain | change) is None
    assert find_devices({"homeassistant/sensor/a/config": b"[" * 100_000}) == []


@pytest.fixture
def broker(admin: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[Broker]:
    monkeypatch.setattr(mqtt, "RETRY_SECONDS", (0.2,))
    monkeypatch.setattr("app.api.mqtt.SEARCH_SECONDS", 0.4)
    broker = Broker()
    assert admin.portal
    admin.portal.call(broker.start)
    yield broker
    admin.portal.call(broker.stop)


def settings(broker: Broker, **more: Any) -> Json:
    login = {"username": USER, "password": PASSWORD}
    return {"host": "127.0.0.1", "port": broker.port, **login, **more}


@pytest.fixture
def connected(admin: TestClient, broker: Broker) -> TestClient:
    response = admin.put("/api/admin/mqtt", json=settings(broker))
    assert response.status_code == 200, response.text
    return admin


def take(admin: TestClient, *names: str) -> dict[str, Json]:
    result = admin.post("/api/admin/mqtt/search").json()
    chosen = [
        {"key": device["key"], "name": device["name"]}
        for device in result["devices"]
        if device["name"] in names
    ]
    assert len(chosen) == len(names)
    response = admin.post("/api/admin/mqtt/devices", json=chosen)
    assert response.status_code == 201, response.text
    return {device["name"]: device for device in response.json()}


def reported(client: TestClient, point: int, value: object, state: str = "current") -> None:
    """Waits until the app knows this."""
    live = client.app.state.live  # type: ignore[attr-defined]
    deadline = time.monotonic() + 5
    while True:
        reading = live.look(point)[1]
        if (reading.value, reading.state) == (value, state):
            return
        assert time.monotonic() < deadline, reading
        time.sleep(0.02)


def test_the_connection_test_explains_problems(admin: TestClient, broker: Broker) -> None:
    def outcome(**more: Any) -> tuple[int, str]:
        response = admin.post("/api/admin/mqtt/test", json=settings(broker, **more))
        return response.status_code, "" if response.status_code == 204 else response.json()[
            "detail"
        ]

    assert outcome() == (204, "")
    assert outcome(password="falsch") == (409, "mqtt_login")
    assert outcome(port=1) == (409, "mqtt_unreachable")
    assert outcome(tls=True)[0] == 409
    assert outcome(host="a b") == (422, "mqtt_host_invalid")


def test_the_password_stays_here(connected: TestClient, broker: Broker) -> None:
    answer = connected.get("/api/admin/mqtt")
    assert answer.json()["has_password"]
    assert PASSWORD not in answer.text
    kept = {key: value for key, value in settings(broker).items() if key != "password"}
    assert connected.put("/api/admin/mqtt", json=kept).status_code == 200
    assert connected.post("/api/admin/mqtt/test", json=kept).status_code == 204
    # Nor does it go to another server.
    other = connected.post("/api/admin/mqtt/test", json=kept | {"host": "example.com"})
    assert (other.status_code, other.json()["detail"]) == (422, "mqtt_password_again")


def test_a_found_lamp_works(connected: TestClient, broker: Broker) -> None:
    slots = take(connected, "Leselampe")["Leselampe"]["slots"]
    with connected.websocket_connect(LIVE) as socket:
        reported(connected, slots["brightness_status"], 50.0)
        assert write(socket, slots["switch"], True) is None
        reported(connected, slots["switch_status"], True)
        assert write(socket, slots["color_temperature"], 2000) is None
        reported(connected, slots["color_temperature_status"], 2000.0)
    # Never retained: the broker would send it again later.
    assert broker.received[0] == ("zigbee2mqtt/Leselampe/set", b'{"state": "ON"}', 2)


def test_a_sent_command_is_not_the_status(connected: TestClient, broker: Broker) -> None:
    slots = take(connected, "Leselampe")["Leselampe"]["slots"]
    broker.answers = False
    with connected.websocket_connect(LIVE) as socket:
        reported(connected, slots["switch_status"], False)
        assert write(socket, slots["switch"], True) is None
    live = connected.app.state.live  # type: ignore[attr-defined]
    assert live.look(slots["switch_status"])[1].value is False


def test_a_device_that_is_gone_is_not_certain(connected: TestClient, broker: Broker) -> None:
    slots = take(connected, "Leselampe")["Leselampe"]["slots"]
    topic = "zigbee2mqtt/Leselampe/availability"
    assert connected.portal
    with connected.websocket_connect(LIVE) as socket:
        reported(connected, slots["switch_status"], False)
        connected.portal.call(broker.publish, topic, '{"state": "offline"}')
        reported(connected, slots["switch_status"], False, "stale")
        assert write(socket, slots["switch"], True) == "device_offline"
        connected.portal.call(broker.publish, topic, '{"state": "online"}')
        reported(connected, slots["switch_status"], False)
    assert broker.received == []


def test_nothing_is_sent_later(connected: TestClient, broker: Broker) -> None:
    slots = take(connected, "Leselampe")["Leselampe"]["slots"]
    port = broker.port
    assert connected.portal
    with connected.websocket_connect(LIVE) as socket:
        reported(connected, slots["switch_status"], False)
        connected.portal.call(broker.stop)
        reported(connected, slots["switch_status"], False, "stale")
        assert write(socket, slots["switch"], True) == "not_connected"
        connected.portal.call(broker.start, port)
        reported(connected, slots["switch_status"], False)
        assert write(socket, slots["brightness"], 100) is None
        reported(connected, slots["brightness_status"], 100.0)
    assert [payload for _, payload, _ in broker.received] == [b'{"brightness": 254}']


def test_the_search_shows_what_is_there(connected: TestClient) -> None:
    result = connected.post("/api/admin/mqtt/search").json()
    assert {"topic": "zigbee2mqtt/Balkon", "sample": '{"temperature": 7.5, "linkquality": 90}'} in (
        result["topics"]
    )
    assert not any(device["known"] for device in result["devices"])
    take(connected, "Markise")
    again = connected.post("/api/admin/mqtt/search").json()
    known = {device["name"]: device["key"] for device in again["devices"] if device["known"]}
    assert list(known) == ["Markise"]
    twice = [{"key": known["Markise"], "name": "Markise"}]
    assert connected.post("/api/admin/mqtt/devices", json=twice).status_code == 409


def test_datapoints_by_hand(connected: TestClient, broker: Broker) -> None:
    path = "/api/admin/mqtt/datapoints"
    body = {
        "name": "Balkon",
        "topic": "zigbee2mqtt/Balkon",
        "path": "temperature",
        "value_type": "number",
        "unit": "°C",
        "writable": False,
    }
    point = connected.post(path, json=body).json()
    with connected.websocket_connect(LIVE):
        reported(connected, point["id"], 7.5)
        # Another field of a topic that is subscribed already.
        changed = connected.put(f"{path}/{point['id']}", json=body | {"path": "linkquality"})
        assert changed.status_code == 200, changed.text
        reported(connected, point["id"], 90.0)
        assert connected.portal
        connected.portal.call(broker.publish, "zigbee2mqtt/Balkon", "kaputt")
        reported(connected, point["id"], 90.0, "stale")

    def refused(**more: Any) -> str:
        response = connected.post(path, json=body | {"path": "x", **more})
        assert response.status_code in (409, 422)
        return str(response.json()["detail"])

    assert refused(topic="a/#") == "mqtt_topic_invalid"
    assert refused(path="linkquality") == "address_in_use"
    assert refused(value_type="switch", on="1", off="1") == "mqtt_same_words"
    assert refused(value_type="percent", low=5, high=5) == "mqtt_range_invalid"
    assert refused(value_type="trigger") == "device_invalid"
    assert refused(value_type="color") == "device_invalid"
    assert connected.delete(f"{path}/{point['id']}").status_code == 204
    assert connected.get(path).json() == []


def test_only_for_admins(app: FastAPI, broker: Broker, client: TestClient) -> None:
    for method, path in (("GET", ""), ("POST", "/search"), ("GET", "/datapoints")):
        assert client.request(method, f"/api/admin/mqtt{path}").status_code == 401


def test_a_refused_login_is_no_connection(admin: TestClient, broker: Broker) -> None:
    assert admin.put("/api/admin/mqtt", json=settings(broker, password="x")).status_code == 200
    with admin.websocket_connect(LIVE) as socket:
        until(socket, lambda m: any(d["error"] == "mqtt_login" for d in m.get("drivers", [])))
