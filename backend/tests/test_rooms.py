from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

from app.device_suggestions import Suggestion, suggest_devices
from app.drivers.knx_dpt import codec_for
from app.knx_project import Project
from app.models import Datapoint, Space, User
from app.security import hash_password

from .conftest import PASSWORD, MakeClient
from .test_knx_import import apply, sample, upload


def points(*rows: str) -> list[Datapoint]:
    """Each row: name | data type | r, w or rw"""
    result = []
    for number, row in enumerate(rows, start=1):
        name, dpt, use = (part.strip() for part in row.split("|"))
        codec = codec_for(dpt)
        assert codec
        result.append(
            Datapoint(
                id=number,
                address=f"1/0/{number}",
                name=name,
                value_type=codec.value_type,
                unit=codec.unit,
                readable="r" in use,
                writable="w" in use,
                imported=True,
                options={"dpt": dpt},
            )
        )
    return result


ROOMS = [
    Space(id=1, source_id="F1", kind="floor", name="EG"),
    Space(id=2, source_id="R1", kind="room", name="Küche"),
    Space(id=3, source_id="R2", kind="room", name="Bad"),
]


def suggest(*rows: str, project: Project | None = None) -> list[Suggestion]:
    return suggest_devices(points(*rows), set(), ROOMS, project or Project(addresses=[]), set())


def test_names_decide_what_belongs_together() -> None:
    light, blind, outlet, window, outside = suggest(
        "Küche Deckenlicht schalten | 1.001 | w",
        "Küche Deckenlicht Status | 1.001 | r",
        "Küche Deckenlicht Dimmwert | 5.001 | w",
        "Küche Deckenlicht Status Dimmwert | 5.001 | r",
        "Bad Jalousie Auf/Ab | 1.008 | w",
        "Bad Jalousie Stopp | 1.007 | w",
        "Bad Jalousie Position | 5.001 | w",
        "Bad Jalousie Status Position | 5.001 | r",
        "Bad Jalousie Lamelle | 5.001 | w",
        "Steckdose Terrasse Ein/Aus | 1.001 | w",
        "EG Fensterkontakt Bad | 1.019 | r",
        "Außentemperatur | 9.001 | r",
    )
    assert (light.kind, light.name, light.space_id) == ("light", "Deckenlicht", 2)
    assert light.slots == {
        "switch": 1,
        "switch_status": 2,
        "brightness": 3,
        "brightness_status": 4,
    }
    assert (blind.kind, blind.name, blind.space_id) == ("blind", "Jalousie", 3)
    assert blind.slots == {"move": 5, "stop": 6, "position": 7, "position_status": 8, "slat": 9}
    assert (outlet.kind, outlet.name) == ("switch", "Steckdose Terrasse")
    assert (window.kind, window.name, window.space_id) == ("window", "EG Fensterkontakt", 3)
    assert (outside.kind, outside.space_id) == ("temperature", None)


def test_ets_functions_win_over_names() -> None:
    project = Project.model_validate(
        {
            "addresses": [],
            "functions": [
                {
                    "id": "F-1",
                    "name": "Insel",
                    "type": "FT-1",
                    "space": "R1",
                    "addresses": [
                        {"address": "1/0/1", "role": "SwitchOnOff"},
                        {"address": "1/0/2", "role": "InfoOnOff"},
                    ],
                }
            ],
        }
    )
    rows = ("LED K7 | 1.001 | w", "Rückmeldung K7 | 1.001 | r")
    (device,) = suggest(*rows, project=project)
    assert (device.name, device.space_id, device.source_id) == ("Insel", 2, "F-1")
    assert device.slots == {"switch": 1, "switch_status": 2}


@pytest.mark.parametrize(
    ("row", "kind"),
    [
        ("Rauchmelder | 1.005 | r", "alarm"),
        ("Bewegung Flur | 1.001 | r", "presence"),
        ("Feuchte | 9.007 | r", "humidity"),
        ("Helligkeit | 9.004 | r", "illuminance"),
        ("Wind | 9.005 | r", "wind"),
        ("Strom | 13.013 | r", "meter"),
        ("Meldung | 16.000 | r", "value"),
    ],
)
def test_displays(row: str, kind: str) -> None:
    (device,) = suggest(row)
    assert (device.kind, device.slots) == (kind, {"value": 1})


def setup(client: TestClient) -> dict[str, Any]:
    result: dict[str, Any] = client.get("/api/admin/rooms").json()
    return result


def home(client: TestClient) -> dict[str, Any]:
    result: dict[str, Any] = client.get("/api/home").json()
    return result


def test_from_the_project_to_the_home(admin: TestClient, tmp_path: Path) -> None:
    apply(admin, upload(admin, sample(tmp_path)))
    suggestions = admin.get("/api/admin/suggestions").json()
    assert [item["name"] for item in suggestions] == ["Deckenlicht", "Temperatur"]
    created = admin.post("/api/admin/devices", json=suggestions)
    assert created.status_code == 201
    assert admin.get("/api/admin/suggestions").json() == []

    shown = home(admin)
    assert [space["name"] for space in shown["spaces"]] == ["Haus", "EG", "Küche"]
    light = shown["devices"][0]
    assert (light["kind"], light["category"]) == ("light", "light")
    assert light["space_id"] == shown["spaces"][2]["id"]

    # A datapoint in use stays, and an import does not touch devices.
    point = f"/api/admin/knx/datapoints/{light['slots']['switch']}"
    refused = admin.delete(point)
    assert (refused.status_code, refused.json()["detail"]) == (409, "datapoint_in_use")
    apply(admin, upload(admin, sample(tmp_path, changed=True)))
    assert home(admin) == shown

    # A deleted device frees its datapoints, but its function is suggested again on purpose.
    assert admin.delete(f"/api/admin/devices/{light['id']}").status_code == 204
    assert admin.delete(point).status_code == 204


def test_rooms_are_managed(admin: TestClient) -> None:
    def add(name: str, kind: str, parent: int | None = None) -> int:
        body = {"name": name, "kind": kind, "parent_id": parent}
        response = admin.post("/api/admin/spaces", json=body)
        assert response.status_code == 201
        return int(response.json()["id"])

    floor = add("EG", "floor")
    kitchen, bath = add("Küche", "room", floor), add("Bad", "room", floor)
    order = admin.put("/api/admin/spaces/order", json={"ids": [bath, kitchen]})
    assert order.status_code == 204
    assert [space["name"] for space in home(admin)["spaces"]] == ["EG", "Bad", "Küche"]

    inside_itself = {"name": "EG", "kind": "floor", "parent_id": bath}
    assert admin.put(f"/api/admin/spaces/{floor}", json=inside_itself).status_code == 422
    assert admin.delete(f"/api/admin/spaces/{floor}").json()["detail"] == "space_not_empty"

    hidden = {"name": "EG", "kind": "floor", "hidden": True}
    assert admin.put(f"/api/admin/spaces/{floor}", json=hidden).status_code == 200
    assert home(admin)["spaces"] == []  # with everything in it
    assert len(setup(admin)["spaces"]) == 3
    assert admin.put("/api/admin/spaces/order", json={"ids": [999]}).status_code == 422


def test_devices_are_checked_and_changed(admin: TestClient) -> None:
    admin.put("/api/admin/simulator", json={"enabled": True})
    choices = {point["address"]: point["id"] for point in setup(admin)["datapoints"]}
    switch = choices["kitchen/light/switch"]
    status = choices["kitchen/light/switch-status"]
    room = admin.post("/api/admin/spaces", json={"name": "Küche", "kind": "room"}).json()["id"]

    def refusal(**changes: object) -> str:
        body = {"kind": "light", "name": "Licht", "slots": {"switch": switch}, **changes}
        response = admin.post("/api/admin/devices", json=[body])
        assert response.status_code == 422
        return str(response.json()["detail"])

    assert refusal(kind="rocket") == "device_invalid"
    assert refusal(slots={}) == "device_invalid"
    assert refusal(slots={"switch": status}) == "device_invalid"  # a status takes no commands
    assert refusal(slots={"brightness": switch}) == "device_invalid"
    assert refusal(slots={"switch": 9999}) == "device_invalid"
    assert refusal(space_id=9999) == "space_invalid"

    body = {"kind": "light", "name": "Licht", "space_id": room, "slots": {"switch": switch}}
    (device,) = admin.post("/api/admin/devices", json=[body]).json()
    slots = {"switch": switch, "switch_status": status}
    changed = admin.put(
        f"/api/admin/devices/{device['id']}", json={**body, "favorite": True, "slots": slots}
    ).json()
    assert (changed["slots"], changed["favorite"]) == (slots, True)

    admin.delete(f"/api/admin/spaces/{room}")
    (kept,) = home(admin)["devices"]
    assert kept["space_id"] is None
    admin.put(f"/api/admin/devices/{device['id']}", json={**kept, "hidden": True})
    assert home(admin)["devices"] == []


def test_the_simulator_offers_its_devices(admin: TestClient) -> None:
    admin.put("/api/admin/simulator", json={"enabled": True})
    found = {(item["kind"], item["name"]) for item in admin.get("/api/admin/suggestions").json()}
    assert {
        ("light", "Küche Deckenlicht"),
        ("light", "Wohnzimmer Stehlampe"),
        ("blind", "Wohnzimmer Jalousie"),
        ("temperature", "Wohnzimmer Heizung: Isttemperatur"),
        ("setpoint", "Wohnzimmer Heizung: Solltemperatur"),
        ("window", "Küche Fenster"),
    } <= found


def test_others_see_and_change_nothing(
    admin: TestClient, app: FastAPI, make_client: MakeClient
) -> None:
    admin.post("/api/admin/spaces", json={"name": "Küche", "kind": "room"})
    with DbSession(app.state.engine) as db:
        db.add(User(username="Gast", password_hash=hash_password(PASSWORD), role="user"))
        db.commit()
    guest = make_client()
    assert guest.get("/api/home").status_code == 401
    guest.post("/api/login", json={"username": "Gast", "password": PASSWORD})
    home = guest.get("/api/home").json()
    assert [home[name] for name in ("views", "spaces", "devices", "plans")] == [[]] * 4
    for method, path in (
        ("GET", "rooms"),
        ("GET", "suggestions"),
        ("POST", "spaces"),
        ("PUT", "spaces/1"),
        ("PUT", "spaces/order"),
        ("DELETE", "spaces/1"),
        ("POST", "devices"),
        ("PUT", "devices/1"),
        ("PUT", "devices/order"),
        ("DELETE", "devices/1"),
    ):
        assert guest.request(method, f"/api/admin/{path}").status_code == 403


def test_finds_the_other_datapoints_of_a_device(admin: TestClient) -> None:
    admin.put("/api/admin/simulator", json={"enabled": True})
    found = {
        point["name"]: point["id"] for point in admin.get("/api/admin/rooms").json()["datapoints"]
    }

    def match(name: str, kind: str) -> set[str]:
        url = f"/api/admin/suggestions/slots?datapoint_id={found[name]}&kind={kind}"
        return set(admin.get(url).json())

    lamp = next(name for name in found if name.startswith("Wohnzimmer Stehlampe"))
    assert match(lamp, "light") == {"switch", "switch_status", "brightness", "brightness_status"}
    assert match(lamp, "switch") == {"switch", "switch_status"}
    blind = next(name for name in found if name.startswith("Wohnzimmer Jalousie"))
    assert {"move", "stop", "position_status", "slat"} <= match(blind, "blind")


def test_many_suggestions_fit_into_one_request(admin: TestClient) -> None:
    admin.put("/api/admin/simulator", json={"enabled": True})
    device = admin.get("/api/admin/suggestions").json()[0]
    many = admin.post("/api/admin/devices", json=[{**device, "name": "x" * 100}] * 1000)
    assert many.status_code == 201
