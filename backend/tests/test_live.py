"""Live connection, rights and drivers through the real API."""

import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from app.api import live as live_api
from app.config import Settings
from app.main import create_app
from app.models import User
from app.security import hash_password

from .conftest import PASSWORD, MakeClient

type Message = dict[str, Any]

# websocket_connect ignores the base_url of the client.
LIVE = "ws://192.168.1.10:3004/api/live"
LIGHT = "Küche Deckenlicht: Schalten"
LIGHT_STATUS = "Küche Deckenlicht: Status"


def enable(client: TestClient, enabled: bool = True) -> None:
    assert client.put("/api/admin/simulator", json={"enabled": enabled}).status_code == 200


def act(client: TestClient, action: str) -> int:
    response = client.post("/api/admin/simulator/action", json={"action": action})
    return int(response.status_code)


def until(socket: WebSocketTestSession, matches: Callable[[Message], bool]) -> Message:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        message: Message = socket.receive_json()
        if matches(message):
            return message
    raise AssertionError("expected message did not arrive")


def snapshot(socket: WebSocketTestSession, settled: bool = True) -> dict[str, Message]:
    """Datapoints by name, after the first values were read."""
    message = until(socket, lambda m: m["type"] == "snapshot")
    points = {point["name"]: point for point in message["datapoints"]}
    while settled and any(p["readable"] and p["state"] != "current" for p in points.values()):
        update = socket.receive_json()
        for value in update.get("values", []):
            next(p for p in points.values() if p["id"] == value["id"]).update(value)
    return points


def value_of(point_id: int, value: object) -> Callable[[Message], bool]:
    return lambda m: any(
        v["id"] == point_id and v["value"] == value and v["state"] == "current"
        for v in m.get("values", [])
    )


def sign_in_user(app: FastAPI, make_client: MakeClient, role: str = "user") -> TestClient:
    with DbSession(app.state.engine) as db:
        db.add(User(username="Mia", password_hash=hash_password(PASSWORD), role=role))
        db.commit()
    client = make_client()
    body = {"username": "Mia", "password": PASSWORD}
    assert client.post("/api/login", json=body).status_code == 200
    return client


def test_two_browsers_see_the_same_reported_value(
    admin: TestClient, app: FastAPI, make_client: MakeClient
) -> None:
    enable(admin)
    other = sign_in_user(app, make_client, role="admin")
    with admin.websocket_connect(LIVE) as one, other.websocket_connect(LIVE) as two:
        points = snapshot(one)
        snapshot(two)
        status = points[LIGHT_STATUS]["id"]
        one.send_json({"type": "write", "id": 7, "datapoint": points[LIGHT]["id"], "value": True})
        result = until(one, lambda m: m["type"] == "result")
        assert result == {"type": "result", "id": 7, "error": None}
        until(one, value_of(status, True))
        until(two, value_of(status, True))


def test_a_sent_value_never_appears_as_status(admin: TestClient) -> None:
    enable(admin)
    with admin.websocket_connect(LIVE) as socket:
        command = snapshot(socket)[LIGHT]
        assert (command["value"], command["state"]) == (None, "unknown")
        message = {"type": "write", "id": 1, "datapoint": command["id"], "value": True}
        socket.send_json(message)
        update = until(socket, lambda m: m["type"] == "values")
        assert command["id"] not in [value["id"] for value in update["values"]]


def test_a_change_outside_the_app_is_pushed(admin: TestClient) -> None:
    enable(admin)
    with admin.websocket_connect(LIVE) as socket:
        status = snapshot(socket)[LIGHT_STATUS]["id"]
        assert act(admin, "wall_switch") == 204
        until(socket, value_of(status, True))


def test_commands_during_an_interruption_are_refused_and_never_sent_later(
    admin: TestClient,
) -> None:
    enable(admin)
    with admin.websocket_connect(LIVE) as socket:
        points = snapshot(socket)
        status = points[LIGHT_STATUS]["id"]
        assert act(admin, "interrupt") == 204
        until(
            socket,
            lambda m: any(v["id"] == status and v["state"] == "stale" for v in m.get("values", [])),
        )
        write = {"type": "write", "id": 1, "datapoint": points[LIGHT]["id"], "value": True}
        socket.send_json(write)
        assert until(socket, lambda m: m["type"] == "result")["error"] == "not_connected"
        assert act(admin, "wall_switch") == 409

        assert act(admin, "restore") == 204
        until(socket, value_of(status, False))
        time.sleep(0.5)  # longer than the simulated delay
        socket.send_json({**write, "datapoint": -1})
        seen: list[Message] = []
        until(socket, lambda m: seen.append(m) or m["type"] == "result")  # type: ignore[func-returns-value]
        assert not any(value_of(status, True)(message) for message in seen)


@pytest.mark.parametrize(
    ("name", "value", "error"),
    [
        (LIGHT, 1, "invalid_value"),
        (LIGHT, None, "invalid_value"),
        (LIGHT_STATUS, True, "not_writable"),
        ("Wohnzimmer Jalousie: Position", 101, "invalid_value"),
        ("Wohnzimmer Jalousie: Position", True, "invalid_value"),
        ("Wohnzimmer Heizung: Solltemperatur", 10**400, "invalid_value"),
        ("Wohnzimmer Jalousie: Stopp", False, "invalid_value"),
    ],
)
def test_bad_commands_are_refused(admin: TestClient, name: str, value: object, error: str) -> None:
    enable(admin)
    with admin.websocket_connect(LIVE) as socket:
        point = snapshot(socket, settled=False)[name]["id"]
        socket.send_json({"type": "write", "id": 1, "datapoint": point, "value": value})
        assert until(socket, lambda m: m["type"] == "result")["error"] == error


def test_users_without_a_view_see_and_operate_nothing(
    admin: TestClient, app: FastAPI, make_client: MakeClient
) -> None:
    enable(admin)
    with admin.websocket_connect(LIVE) as socket:
        light = snapshot(socket)[LIGHT]["id"]
    user = sign_in_user(app, make_client)
    with user.websocket_connect(LIVE) as socket:
        first = socket.receive_json()
        assert first == {"type": "snapshot", "drivers": [], "datapoints": []}
        assert act(admin, "wall_switch") == 204
        seen: list[Message] = []
        for datapoint in (light, 999_999):
            write = {"type": "write", "id": datapoint, "datapoint": datapoint, "value": True}
            socket.send_json(write)
            seen.append(until(socket, lambda m: seen.append(m) or m["type"] == "result"))  # type: ignore[func-returns-value]
        assert {m["error"] for m in seen if m["type"] == "result"} == {"not_allowed"}
        assert all(m["type"] != "values" and not m.get("drivers") for m in seen)
    assert user.get("/api/admin/simulator").status_code == 403
    assert act(user, "interrupt") == 403


def close_code(socket: WebSocketTestSession) -> int:
    with pytest.raises(WebSocketDisconnect) as closed:
        until(socket, lambda m: False)
    return closed.value.code


def test_live_needs_a_session_and_the_right_origin(
    admin: TestClient, make_client: MakeClient
) -> None:
    with make_client().websocket_connect(LIVE) as socket:
        assert close_code(socket) == 4401
    with (
        pytest.raises(WebSocketDisconnect) as refused,
        admin.websocket_connect(LIVE, headers={"Origin": "http://evil.example"}),
    ):
        pass
    assert refused.value.code == 1008
    with admin.websocket_connect(LIVE, headers={"Origin": "http://192.168.1.10:3004"}) as ok:
        assert ok.receive_json()["type"] == "snapshot"


def test_signing_out_closes_the_live_connection(admin: TestClient) -> None:
    with admin.websocket_connect(LIVE) as socket:
        assert admin.post("/api/logout").status_code == 204
        assert close_code(socket) == 4401


def test_lost_rights_and_deleted_sessions_reach_open_connections(
    admin: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_api, "HEARTBEAT_SECONDS", 0.05)
    enable(admin)
    with admin.websocket_connect(LIVE) as socket:
        assert snapshot(socket)
        with DbSession(app.state.engine) as db:
            db.query(User).update({"role": "user"})
            db.commit()
        assert until(socket, lambda m: m["type"] == "snapshot")["datapoints"] == []
        with DbSession(app.state.engine) as db:
            db.delete(db.query(User).one())
            db.commit()
        assert close_code(socket) == 4401


@pytest.mark.parametrize("text", ["nonsense", "[]", '{"type":"write","id":"1"}', "[" * 4000])
def test_malformed_messages_end_the_connection(admin: TestClient, text: str) -> None:
    with admin.websocket_connect(LIVE) as socket:
        socket.send_text(text)
        assert close_code(socket) == 1008


def test_simulator_keeps_its_datapoints_across_restarts(settings: Settings) -> None:
    ids: list[set[int]] = []
    for _ in range(2):
        with TestClient(create_app(settings), base_url="http://192.168.1.10:3004") as client:
            local = TestClient(
                client.app, base_url="http://192.168.1.10:3004", client=("192.168.1.20", 1)
            )
            local.headers["X-KNX-Visu"] = "1"
            local.portal = client.portal
            body = {"username": "Jan", "password": PASSWORD}
            if local.post("/api/setup", json=body).status_code == 409:
                local.post("/api/login", json=body)
                assert local.get("/api/admin/simulator").json() == {"enabled": True}
            else:
                enable(local)
            with local.websocket_connect(LIVE) as socket:
                ids.append({point["id"] for point in snapshot(socket).values()})
            if len(ids) == 2:
                enable(local, False)
                with local.websocket_connect(LIVE) as socket:
                    assert snapshot(socket) == {}
                assert act(local, "restore") == 409
    assert ids[0] == ids[1]
    assert len(ids[0]) > 10
