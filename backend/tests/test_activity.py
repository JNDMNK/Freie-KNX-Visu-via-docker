"""The log of commands and what scenes may send."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import activity

from .conftest import MakeClient
from .test_live import LIVE, snapshot
from .test_views import House, house, sign_in, write

__all__ = ["house"]
LOG = "/api/admin/activity"


def entries(client: TestClient, **query: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get(LOG, params=query).json()["entries"]
    return found


def test_the_log_names_the_user_the_device_and_the_result(
    house: House, make_client: MakeClient
) -> None:
    points = {
        point["name"]: point["id"]
        for point in house.admin.get("/api/admin/rooms").json()["datapoints"]
    }
    scenes = [
        {
            "kind": "scene",
            "name": name,
            "number": number,
            "slots": {"scene": points["Haus: Szenen"]},
        }
        for name, number in (("Film", 1), ("Kochen", 2))
    ]
    film, _ = house.admin.post("/api/admin/devices", json=scenes).json()
    house.user({house.view(spaces=[house.kitchen], devices_shown=[film["id"]]): True})
    mia = sign_in(make_client())
    light = house.device(house.kitchen)["slots"]
    with mia.websocket_connect(LIVE) as socket:
        snapshot(socket)
        assert write(socket, light["switch"]) is None
        assert write(socket, film["slots"]["scene"], 1) is None
        assert write(socket, film["slots"]["scene"], 2) == "not_allowed"
        assert write(socket, light["switch"], {"big": "x" * 500}) == "invalid_value"

    invalid, foreign, scene, switched = entries(house.admin)
    assert (switched["who"], switched["device"], switched["room"]) == (
        "Mia",
        "Deckenlicht",
        "Küche",
    )
    assert (switched["slot"], switched["value"], switched["error"]) == ("switch", True, None)
    assert (scene["device"], scene["value"]) == ("Film", 1)
    assert (foreign["device"], foreign["error"]) == ("Kochen", "not_allowed")
    assert (invalid["value"], invalid["error"]) == (None, "invalid_value")

    assert len(entries(house.admin, before=scene["id"])) == 1
    assert [item["device"] for item in entries(house.admin, search="mia film")] == ["Film"]
    assert entries(house.admin, search="100%") == []
    assert mia.get(LOG).status_code == 403


def test_the_log_does_not_grow_forever(house: House, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(activity, "KEEP_ENTRIES", 3)
    light = house.device(house.kitchen)["slots"]["switch"]
    with house.admin.websocket_connect(LIVE) as socket:
        snapshot(socket)
        for _ in range(5):
            write(socket, light)
    assert len(entries(house.admin)) == 3
