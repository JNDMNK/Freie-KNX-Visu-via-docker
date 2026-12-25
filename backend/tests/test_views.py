"""Views, users and their rights: nobody may read or operate what was not given to them."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession
from starlette.websockets import WebSocketDisconnect

from app.access import access_for
from app.models import Datapoint, User, ViewGrant

from .conftest import PASSWORD, MakeClient
from .test_live import LIVE, enable, snapshot, until
from .test_plans import PLANS, add_plan

type Json = dict[str, Any]


class House:
    """Kitchen and bedroom on one floor, each with the devices of the simulator."""

    def __init__(self, admin: TestClient) -> None:
        self.admin = admin
        enable(admin)
        self.floor = self.space("EG", kind="floor")
        self.kitchen = self.space("Küche", parent_id=self.floor)
        self.living = self.space("Wohnzimmer", parent_id=self.floor)
        found = admin.get("/api/admin/suggestions").json()
        response = admin.post("/api/admin/devices", json=found)
        assert response.status_code == 201, response.text
        self.devices: list[Json] = response.json()

    def space(self, name: str, kind: str = "room", **more: Any) -> int:
        body = {"name": name, "kind": kind, **more}
        return int(self.admin.post("/api/admin/spaces", json=body).json()["id"])

    def device(self, space: int, kind: str = "light") -> Json:
        return next(d for d in self.devices if (d["space_id"], d["kind"]) == (space, kind))

    def view(self, name: str = "Ansicht", **more: Any) -> int:
        response = self.admin.post("/api/admin/views", json={"name": name, **more})
        assert response.status_code == 201, response.text
        return int(response.json()["id"])

    def user(self, views: dict[int, bool], name: str = "Mia") -> int:
        """For each view: whether the user may operate."""
        response = self.admin.post(
            "/api/admin/users", json={"password": PASSWORD, **user_body(name, views)}
        )
        assert response.status_code == 201, response.text
        return int(response.json()["id"])


def user_body(name: str, views: dict[int, bool], role: str = "user") -> Json:
    grants = [{"view_id": view, "operate": operate} for view, operate in views.items()]
    return {"username": name, "role": role, "grants": grants}


def sign_in(client: TestClient, name: str = "Mia", password: str = PASSWORD) -> TestClient:
    response = client.post("/api/login", json={"username": name, "password": password})
    assert response.status_code == 200
    return client


@pytest.fixture
def house(admin: TestClient) -> House:
    return House(admin)


def write(socket: Any, datapoint: int, value: object = True) -> str | None:
    socket.send_json({"type": "write", "id": 1, "datapoint": datapoint, "value": value})
    error: str | None = until(socket, lambda m: m["type"] == "result")["error"]
    return error


def test_a_user_gets_only_what_is_in_the_view(house: House, make_client: MakeClient) -> None:
    view = house.view(spaces=[house.kitchen])
    house.user({view: True})
    mia = sign_in(make_client())
    home = mia.get("/api/home").json()
    assert home["view"] == view
    # The floor gives the kitchen its place, but the living room stays unknown.
    assert [space["name"] for space in home["spaces"]] == ["EG", "Küche"]
    assert home["devices"]
    assert {device["space_id"] for device in home["devices"]} == {house.kitchen}

    ours, foreign = house.device(house.kitchen)["slots"], house.device(house.living)["slots"]
    with mia.websocket_connect(LIVE) as socket:
        names = snapshot(socket)
        assert names
        assert all(name.startswith("Küche") for name in names)
        assert write(socket, foreign["switch"]) == "not_allowed"
        assert write(socket, 999_999) == "not_allowed"  # the same answer, so nothing is revealed
        assert write(socket, ours["switch_status"]) == "not_allowed"
        assert write(socket, ours["switch"]) is None


def test_only_looking_leaves_no_way_to_operate(house: House, make_client: MakeClient) -> None:
    view = house.view(spaces=[house.kitchen])
    house.user({view: False})
    mia = sign_in(make_client())
    light = house.device(house.kitchen)
    shown = next(d for d in mia.get("/api/home").json()["devices"] if d["id"] == light["id"])
    assert set(shown["slots"]) == {name for name in light["slots"] if name.endswith("_status")}
    with mia.websocket_connect(LIVE) as socket:
        assert light["slots"]["switch_status"] in [p["id"] for p in snapshot(socket).values()]
        assert write(socket, light["slots"]["switch"]) == "not_allowed"


def test_rights_add_up_over_all_views(house: House, make_client: MakeClient) -> None:
    kitchen, floor = house.view(spaces=[house.kitchen]), house.view(spaces=[house.floor])
    other = house.view("Technik")
    house.user({kitchen: True, floor: False})
    mia = sign_in(make_client())
    home = mia.get(f"/api/home?view={floor}").json()
    assert (home["view"], [view["id"] for view in home["views"]]) == (floor, [kitchen, floor])
    assert not any("switch" in device["slots"] for device in home["devices"])
    assert any("switch" in d["slots"] for d in mia.get("/api/home").json()["devices"])
    # A view of somebody else leads to the first own one.
    assert mia.get(f"/api/home?view={other}").json()["view"] == kitchen
    with mia.websocket_connect(LIVE) as socket:
        snapshot(socket)
        assert write(socket, house.device(house.kitchen)["slots"]["switch"]) is None
        assert write(socket, house.device(house.living)["slots"]["switch"]) == "not_allowed"


def test_single_devices_and_hidden_ones(house: House, make_client: MakeClient) -> None:
    left_out, extra = house.device(house.kitchen), house.device(house.living)
    view = house.view(
        spaces=[house.kitchen], devices_left_out=[left_out["id"]], devices_shown=[extra["id"]]
    )
    house.user({view: True})
    mia = sign_in(make_client())

    def shown() -> set[int]:
        return {device["id"] for device in mia.get("/api/home").json()["devices"]}

    assert left_out["id"] not in shown()
    assert extra["id"] in shown()
    with mia.websocket_connect(LIVE) as socket:
        snapshot(socket)
        assert write(socket, left_out["slots"]["switch"]) == "not_allowed"

    body = {"name": "Wohnzimmer", "kind": "room", "parent_id": house.floor, "hidden": True}
    house.admin.put(f"/api/admin/spaces/{house.living}", json=body)
    assert extra["id"] not in shown()


def test_open_connections_follow_changed_rights(house: House, make_client: MakeClient) -> None:
    view = house.view(spaces=[house.kitchen])
    user = house.user({view: True})
    mia = sign_in(make_client())
    switch = house.device(house.kitchen)["slots"]["switch"]
    with mia.websocket_connect(LIVE) as socket:
        assert snapshot(socket)
        # Without waiting for the next heartbeat.
        house.admin.put(f"/api/admin/views/{view}", json={"name": "Neu", "spaces": [house.living]})
        names = [p["name"] for p in until(socket, lambda m: m["type"] == "snapshot")["datapoints"]]
        assert names
        assert not any(name.startswith("Küche") for name in names)
        assert write(socket, switch) == "not_allowed"

        house.admin.put(f"/api/admin/users/{user}", json=user_body("Mia", {}))
        until(socket, lambda m: m["type"] == "snapshot" and not m["datapoints"])
    house.admin.delete(f"/api/admin/views/{view}")
    assert mia.get("/api/home").json()["views"] == []


def test_the_rights_for_one_command_are_the_same_and_never_old(
    house: House, app: FastAPI, make_client: MakeClient
) -> None:
    kitchen = house.view(spaces=[house.kitchen])
    points = house.admin.get("/api/admin/rooms").json()["datapoints"]
    address = next(point["id"] for point in points if point["value_type"] == "scene")
    # Two scenes on one address, and only one of them is granted.
    scenes = [
        {"kind": "scene", "name": f"Szene {n}", "number": n, "slots": {"scene": address}}
        for n in (1, 2)
    ]
    first, _ = house.admin.post("/api/admin/devices", json=scenes).json()
    house.user({kitchen: True, house.view("Szenen", devices_shown=[first["id"]]): True})
    house.user({house.view("Alles", spaces=[house.floor]): False}, name="Ole")
    with DbSession(app.state.engine) as db:
        values = [True, False, *range(1, 5)]
        for user in db.scalars(select(User).where(User.role == "user")):
            everything = access_for(db, user)
            for point in db.scalars(select(Datapoint.id)):
                one = access_for(db, user, point)
                assert one.can_view(point) == everything.can_view(point)
                assert one.can_operate(point) == everything.can_operate(point)
                assert [one.can_send(point, value) for value in values] == [
                    everything.can_send(point, value) for value in values
                ]

    switch = house.device(house.kitchen)["slots"]["switch"]
    mia = sign_in(make_client())
    with mia.websocket_connect(LIVE) as socket:
        assert snapshot(socket)
        assert write(socket, switch) is None
        assert write(socket, address, 1) is None
        assert write(socket, address, 2) == "not_allowed"
        assert write(socket, 10**30) == "not_allowed"
        # Nobody announces this change, and the next heartbeat is far away.
        with DbSession(app.state.engine) as db:
            db.execute(update(ViewGrant).values(operate=False))
            db.commit()
        assert write(socket, switch) == "not_allowed"


def test_plans_belong_to_views(house: House, make_client: MakeClient) -> None:
    ours, foreign, draft = (add_plan(house.admin, name) for name in ("EG", "OG", "Keller"))
    kitchen, living = house.device(house.kitchen), house.device(house.living)
    symbols = [
        {"id": "a", "device_id": kitchen["id"], "x": 0.1, "y": 0.1},
        {"id": "b", "device_id": living["id"], "x": 0.2, "y": 0.1},
        {"id": "c", "plan_id": foreign["id"], "x": 0.3, "y": 0.1},
        {"id": "d", "space_id": house.living, "x": 0.4, "y": 0.1},
        {"id": "e", "space_id": house.kitchen, "x": 0.5, "y": 0.1},
    ]
    house.admin.put(f"{PLANS}/{ours['id']}/draft", json={"symbols": symbols})
    for plan in (ours, foreign):
        assert house.admin.post(f"{PLANS}/{plan['id']}/publish").status_code == 200
    view = house.view(spaces=[house.kitchen], plans=[ours["id"], draft["id"]])
    house.user({view: False})
    mia = sign_in(make_client())
    (plan,) = mia.get("/api/home").json()["plans"]
    assert [symbol["id"] for symbol in plan["symbols"]] == ["a", "e"]
    status = [mia.get(item["image"]).status_code for item in (ours, foreign, draft)]
    assert status == [200, 404, 404]


def test_a_deleted_device_leaves_no_right_to_the_next_one(house: House) -> None:
    light = house.device(house.kitchen)
    view = house.view(devices_shown=[light["id"]])
    plan = add_plan(house.admin)
    symbol = {"id": "a", "device_id": light["id"], "x": 0.1, "y": 0.1}
    house.admin.put(f"{PLANS}/{plan['id']}/draft", json={"symbols": [symbol]})
    house.admin.post(f"{PLANS}/{plan['id']}/publish")
    for device in house.devices:
        house.admin.delete(f"/api/admin/devices/{device['id']}")
    body = {key: value for key, value in light.items() if key not in ("id", "category")}
    (new,) = house.admin.post("/api/admin/devices", json=[body]).json()
    assert new["id"] in {device["id"] for device in house.devices}  # SQLite uses ids again
    (saved,) = house.admin.get("/api/admin/views").json()
    assert (saved["id"], saved["devices_shown"]) == (view, [])
    assert house.admin.get("/api/home").json()["plans"][0]["symbols"] == []


def test_settings_of_a_view_are_kept_and_checked(house: House) -> None:
    settings = {
        "mode": "both",
        "start": "karte",
        "pc": {"start": "raeume", "tiles": "small", "hidden": ["favorites"]},
    }
    first, second = house.view("Eins", settings=settings), house.view("Zwei")
    shown = house.admin.get(f"/api/home?view={first}").json()["settings"]
    assert (shown["start"], shown["pc"]) == ("karte", settings["pc"])
    assert shown["phone"] == {"start": None, "tiles": "medium", "hidden": []}
    for wrong in ({"mode": "x"}, {"pc": {"start": "javascript:alert(1)"}}):
        body = {"name": "Drei", "settings": wrong}
        assert house.admin.post("/api/admin/views", json=body).status_code == 422

    house.admin.put("/api/admin/views/order", json={"ids": [second, first]})
    assert [v["name"] for v in house.admin.get("/api/admin/views").json()] == ["Zwei", "Eins"]


def test_users_cannot_manage_anything(house: House, make_client: MakeClient) -> None:
    house.user({house.view(): True})
    mia = sign_in(make_client())
    for path in ("users", "views", "rooms", "plans", "knx"):
        assert mia.get(f"/api/admin/{path}").status_code == 403
    body = {**user_body("Eva", {}, role="admin"), "password": PASSWORD}
    assert mia.post("/api/admin/users", json=body).status_code == 403
    assert make_client().get("/api/admin/users").status_code == 401


def test_managing_users(house: House, make_client: MakeClient) -> None:
    admin = house.admin
    mia_id = house.user({})
    double = {**user_body("mia", {}), "password": PASSWORD}
    assert admin.post("/api/admin/users", json=double).json()["detail"] == "username_taken"
    short = {**user_body("Eva", {}), "password": "kurz"}
    assert admin.post("/api/admin/users", json=short).status_code == 422
    mia = sign_in(make_client())

    # Another password or role signs the user out everywhere, a new name does not.
    url = f"/api/admin/users/{mia_id}"
    with mia.websocket_connect(LIVE) as socket:
        assert admin.put(url, json=user_body("Maria", {})).json()["username"] == "Maria"
        until(socket, lambda m: m["type"] == "snapshot")
        body = {**user_body("Maria", {}), "password": "ein neues Passwort"}
        assert admin.put(url, json=body).status_code == 200
        with pytest.raises(WebSocketDisconnect) as closed:
            until(socket, lambda m: False)
    assert closed.value.code == 4401
    assert mia.get("/api/home").status_code == 401
    sign_in(mia, "Maria", "ein neues Passwort")
    admin.put(url, json=user_body("Maria", {}, role="admin"))
    assert mia.get("/api/home").status_code == 401
    sign_in(mia, "Maria", "ein neues Passwort")
    assert mia.get("/api/admin/users").status_code == 200

    assert admin.delete(url).status_code == 204
    assert mia.get("/api/home").status_code == 401
    assert [user["username"] for user in admin.get("/api/admin/users").json()] == ["Jan"]


def test_an_admin_cannot_lock_everyone_out(admin: TestClient) -> None:
    (jan,) = admin.get("/api/admin/users").json()
    url = f"/api/admin/users/{jan['id']}"
    assert admin.delete(url).json()["detail"] == "own_account"
    assert admin.put(url, json=user_body("Jan", {})).json()["detail"] == "own_account"
    # The own session goes on after a new password.
    body = {**user_body("Jan", {}, role="admin"), "password": "ein neues Passwort"}
    assert admin.put(url, json=body).status_code == 200
    assert admin.get("/api/admin/users").status_code == 200


def test_everyone_can_change_the_own_password(house: House, make_client: MakeClient) -> None:
    house.user({})
    here, there = sign_in(make_client()), sign_in(make_client())
    body = {"current": "falsch", "new": "ein neues Passwort"}
    assert here.put("/api/password", json=body).json()["detail"] == "wrong_password"
    body["current"] = PASSWORD
    assert here.put("/api/password", json=body).status_code == 204
    assert here.get("/api/home").status_code == 200
    assert there.get("/api/home").status_code == 401
    sign_in(there, password="ein neues Passwort")

    body = {"current": "falsch", "new": "ein neues Passwort"}
    codes = [here.put("/api/password", json=body).status_code for _ in range(12)]
    assert codes[-1] == 429
    assert make_client().put("/api/password", json=body).status_code == 401
