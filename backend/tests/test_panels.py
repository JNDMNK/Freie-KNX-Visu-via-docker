"""Wall panels: the address is the only key, it works at home only and shows only its view."""

import io
import re
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from starlette.websockets import WebSocketDisconnect

from app.models import Device
from app.panel.status import number, toggle_of

from .conftest import PROXY_IP, MakeClient
from .test_live import act
from .test_plans import PLANS, add_plan
from .test_views import House

LIVE = "ws://192.168.1.10:3004/panel/ws"
PANELS = "/api/admin/panels"


@pytest.fixture
def house(admin: TestClient) -> House:
    return House(admin)


def add_panel(house: House, view: int, operate: bool = True) -> dict[str, Any]:
    body = {"name": "Flur", "view_id": view, "operate": operate}
    response = house.admin.post(PANELS, json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def command(client: TestClient, key: str, device: int, slot: str, value: object) -> object:
    body = {"device": device, "slot": slot, "value": value}
    response = client.post("/panel/command", json=body, headers={"X-Panel-Key": key})
    assert response.status_code == 200, response.text
    return response.json()["error"]


def state(client: TestClient, key: str) -> Any:
    response = client.get("/panel/state", headers={"X-Panel-Key": key})
    assert response.status_code == 200
    return response.json()


def test_a_panel_shows_only_its_view(house: House, make_client: MakeClient) -> None:
    key = add_panel(house, house.view(spaces=[house.kitchen]))["key"]
    panel = make_client("192.168.1.77", csrf=False)
    base = f"/panel/p/{key}"
    start = panel.get(base)
    assert start.status_code == 200
    assert "Küche" in start.text
    assert "Wohnzimmer" not in start.text
    assert start.headers["Cache-Control"] == "no-store"
    light, other = house.device(house.kitchen), house.device(house.living)
    assert light["name"] in panel.get(f"{base}/raum/{house.kitchen}").text
    assert 'data-slot="switch"' in panel.get(f"{base}/geraet/{light['id']}").text
    for hidden in (f"raum/{house.living}", f"geraet/{other['id']}", "karte/99", "etwas"):
        page = panel.get(f"{base}/{hidden}")
        assert page.status_code == 200, hidden
        assert "Wohnzimmer" not in page.text
    assert f"d{other['id']}" not in state(panel, key)["cells"]
    assert command(panel, key, other["id"], "switch", True) == "not_allowed"


def test_commands_wait_for_the_bus(house: House, make_client: MakeClient) -> None:
    key = add_panel(house, house.view(spaces=[house.kitchen]))["key"]
    panel = make_client("192.168.1.77", csrf=False)
    light = house.device(house.kitchen)
    cell = f"d{light['id']}"
    with panel.websocket_connect(LIVE) as socket:
        socket.send_text(key)
        cells: dict[str, Any] = {}

        def wait_for(active: bool) -> None:
            while cells.get(cell, {}).get("active") is not active:
                cells.update(socket.receive_json()["cells"])

        assert cell in socket.receive_json()["cells"]
        for on in (True, False, True):
            assert command(panel, key, light["id"], "switch", on) is None
            wait_for(on)
        assert cells["c-lights"]["text"] == "1 Licht an"

    act(house.admin, "interrupt")
    assert command(panel, key, light["id"], "switch", False) == "not_connected"
    now = state(panel, key)
    assert now["interrupted"]
    assert now["cells"][cell]["state"] == "stale"
    assert now["cells"][cell]["text"].startswith("Veraltet, zuletzt Ein")
    assert now["cells"][cell]["toggle"] is None


def test_looking_only(house: House, make_client: MakeClient) -> None:
    key = add_panel(house, house.view(spaces=[house.kitchen]), operate=False)["key"]
    panel = make_client("192.168.1.77", csrf=False)
    light = house.device(house.kitchen)
    page = panel.get(f"/panel/p/{key}/geraet/{light['id']}").text
    assert 'data-slot="switch"' not in page
    assert state(panel, key)["cells"][f"d{light['id']}"]["toggle"] is None
    assert command(panel, key, light["id"], "switch", True) == "not_allowed"


@pytest.mark.parametrize("ip", ["203.0.113.9", PROXY_IP])
def test_the_address_works_at_home_only(house: House, make_client: MakeClient, ip: str) -> None:
    key = add_panel(house, house.view(spaces=[house.kitchen]))["key"]
    client = make_client(ip)
    if ip == PROXY_IP:
        client.headers["X-Forwarded-For"] = "192.168.1.20"
    assert client.get(f"/panel/p/{key}").status_code == 403
    assert client.get("/panel/state", headers={"X-Panel-Key": key}).status_code == 403
    body = {"device": 1, "slot": "switch", "value": True}
    assert client.post("/panel/command", json=body, headers={"X-Panel-Key": key}).status_code == 403
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(LIVE):
        pass


def test_a_foreign_site_cannot_connect(house: House, make_client: MakeClient) -> None:
    client = make_client()
    headers = {"Origin": "http://evil.example"}
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(LIVE, headers=headers):
        pass


def test_withdrawing_an_address_works_at_once(house: House, make_client: MakeClient) -> None:
    added = add_panel(house, house.view(spaces=[house.kitchen]))
    panel = make_client("192.168.1.77", csrf=False)
    (listed,) = house.admin.get(PANELS).json()
    assert "key" not in listed
    with panel.websocket_connect(LIVE) as socket:
        socket.send_text(added["key"])
        socket.receive_json()
        renewed = house.admin.post(f"{PANELS}/{added['id']}/key").json()
        with pytest.raises(WebSocketDisconnect) as closed:
            while True:
                socket.receive_json()
        assert closed.value.code == 4401
    old = panel.get(f"/panel/p/{added['key']}")
    assert old.status_code == 404
    assert "gilt nicht mehr" in old.text
    assert panel.get(f"/panel/p/{renewed['key']}").status_code == 200
    assert house.admin.delete(f"{PANELS}/{added['id']}").status_code == 204
    assert panel.get(f"/panel/p/{renewed['key']}").status_code == 404


def test_only_admins_manage_panels(house: House, client: TestClient) -> None:
    view = house.view()
    assert client.get(PANELS).status_code == 401
    assert client.get(f"{PANELS}/preview/{view}").status_code == 401
    body = {"name": "Flur", "view_id": 99, "operate": True}
    assert house.admin.post(PANELS, json=body).json()["detail"] == "view_missing"


def test_plans_come_in_fitting_sizes(house: House, make_client: MakeClient) -> None:
    plan = add_plan(house.admin)["id"]
    light = house.device(house.kitchen)
    symbol = {"id": "a", "device_id": light["id"], "x": 0.5, "y": 0.5, "size": 0.1}
    assert house.admin.put(f"{PLANS}/{plan}/draft", json={"symbols": [symbol]}).status_code < 300
    assert house.admin.post(f"{PLANS}/{plan}/publish").status_code < 300
    view = house.view(spaces=[house.kitchen], plans=[plan])
    key = add_panel(house, view)["key"]
    panel = make_client("192.168.1.77", csrf=False)
    page = panel.get(f"/panel/p/{key}/karte").text
    assert f'data-cell="d{light["id"]}"' in page
    source = re.search(r'data-src="([^"]+)"', page)
    assert source
    address = source[1].replace("&amp;", "&")
    response = panel.get(address + "480")
    assert response.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(response.content)) as image:
        assert image.width <= 480
        assert image.mode == "RGB"
    assert panel.get(address + "9999").status_code == 404
    assert panel.get(address.replace(key, "falsch") + "480").status_code == 404

    preview = house.admin.get(f"{PANELS}/preview/{view}")
    assert preview.status_code == 200
    assert 'data-key=""' in preview.text
    assert key not in preview.text


def test_texts_and_taps() -> None:
    assert [number(value) for value in (21.0, 21.46, -3.5, 1234.5, 100)] == [
        "21",
        "21,5",
        "-3,5",
        "1.234,5",
        "100",
    ]
    light, scene = Device(kind="light"), Device(kind="scene", number=7)
    assert toggle_of(light, {"switch": 1, "brightness": 2}, True) == ("switch", False)
    assert toggle_of(light, {"position": 1}, False) == ("position", 100)
    assert toggle_of(light, {"switch": 1}, None) is None
    assert toggle_of(scene, {"scene": 1}, None) == ("scene", 7)
    assert toggle_of(Device(kind="button", inverted=True), {"press": 1}, None) == ("press", False)


def test_colors_heating_and_scenes(house: House, make_client: MakeClient) -> None:
    """Everything that is more than on and off, through the pages and commands of a panel."""
    points = {
        point["name"]: point["id"]
        for point in house.admin.get("/api/admin/rooms").json()["datapoints"]
    }
    more: list[dict[str, Any]] = [
        {
            "kind": "scene",
            "name": "Kochen",
            "number": 2,
            "slots": {"scene": points["Haus: Szenen"]},
        },
        {"kind": "button", "name": "Alles aus", "slots": {"press": points["Haus: Alles aus"]}},
    ]
    for item in more:
        item["space_id"] = house.kitchen
    scene, button = house.admin.post("/api/admin/devices", json=more).json()
    key = add_panel(house, house.view(spaces=[house.floor]))["key"]
    panel = make_client("192.168.1.77", csrf=False)
    strip = next(device for device in house.devices if device["name"] == "LED Band")
    heating = house.device(house.living, "heating")

    def wait_for(device: dict[str, Any], part: str, slot: str, value: object) -> None:
        deadline = time.monotonic() + 5
        while state(panel, key)["cells"][f"d{device['id']}"][part].get(slot) != value:
            assert time.monotonic() < deadline
            time.sleep(0.05)

    base = f"/panel/p/{key}"
    assert "Warmweiß" in panel.get(f"{base}/geraet/{strip['id']}").text
    assert command(panel, key, strip["id"], "color", "#0000ff00") is None
    wait_for(strip, "chosen", "color", "#0000ff00")
    assert command(panel, key, strip["id"], "color", "#0000ff") == "invalid_value"
    assert command(panel, key, strip["id"], "color_temperature", 4000) is None
    wait_for(strip, "levels", "color_temperature", 4000.0)

    assert "Betriebsart" in panel.get(f"{base}/geraet/{heating['id']}").text
    assert command(panel, key, heating["id"], "mode", "economy") is None
    wait_for(heating, "chosen", "mode", "economy")
    wait_for(heating, "levels", "setpoint", 17.5)
    assert command(panel, key, heating["id"], "setpoint", 20.5) is None
    wait_for(heating, "levels", "setpoint", 20.5)
    assert "Soll 20,5 °C" in state(panel, key)["cells"][f"d{heating['id']}"]["text"]
    assert command(panel, key, heating["id"], "mode", "party") == "invalid_value"

    assert "Kochen" in panel.get(f"{base}/szenen").text
    assert state(panel, key)["cells"][f"d{scene['id']}"]["toggle"] == ["scene", 2]
    # The address knows 64 scenes, the panel was given one of them.
    assert command(panel, key, scene["id"], "scene", 1) == "not_allowed"
    assert command(panel, key, scene["id"], "scene", 2) is None
    wait_for(strip, "chosen", "color", "#ffffffff")
    assert command(panel, key, button["id"], "press", True) is None
    wait_for(strip, "levels", "brightness", 0.0)
