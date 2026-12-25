"""Commands at a time of day or with the sun."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.models import Schedule, utcnow
from app.place import Place
from app.schedules import Scheduler, is_due, next_run
from app.sun import sun_event

from .conftest import MakeClient
from .test_activity import entries
from .test_live import act
from .test_views import House, house, sign_in

__all__ = ["house"]

BERLIN = Place(timezone="Europe/Berlin", latitude=52.52, longitude=13.405)
DAILY = [0, 1, 2, 3, 4, 5, 6]


def at(text: str) -> datetime:
    """A moment in Berlin."""
    return datetime.fromisoformat(text).replace(tzinfo=BERLIN.zone).astimezone(UTC)


def schedule(**more: Any) -> Schedule:
    fields: dict[str, Any] = {
        "enabled": True,
        "days": DAILY,
        "start": "time",
        "minute": 0,
        "offset": 0,
        "earliest": None,
        "latest": None,
    }
    return Schedule(**fields | more)


@pytest.mark.parametrize(
    ("day", "rise", "set_"),
    [("2026-12-25", "08:17", "15:56"), ("2026-06-21", "04:43", "21:33")],
)
def test_the_sun_over_berlin(day: str, rise: str, set_: str) -> None:
    for rising, clock in ((True, rise), (False, set_)):
        found = sun_event(date.fromisoformat(day), 52.52, 13.405, rising)
        assert found
        assert abs(found - at(f"{day}T{clock}")) <= timedelta(minutes=1)


def test_the_sun_does_not_always_rise() -> None:
    assert sun_event(date(2026, 12, 25), 78.2, 15.6, True) is None
    # Far in the east and west the event still belongs to the local day.
    for longitude in (-179.0, 179.0):
        noon = datetime(2026, 3, 1, 12, tzinfo=UTC) - timedelta(hours=longitude / 15)
        found = sun_event(date(2026, 3, 1), 0, longitude, True)
        assert found
        assert timedelta(hours=5) < noon - found < timedelta(hours=7)


@pytest.mark.parametrize(
    ("fields", "after", "expected"),
    [
        ({"minute": 7 * 60}, "2026-12-25T06:59", "2026-12-25T07:00"),
        ({"minute": 7 * 60}, "2026-12-25T07:00", "2026-12-26T07:00"),
        ({"minute": 7 * 60, "days": [4]}, "2026-12-25T07:00", "2027-01-01T07:00"),
        # Summer time: 2:30 does not exist on that day, and exists twice on the other.
        ({"minute": 150}, "2026-03-29T00:00", "2026-03-29T03:30"),
        ({"minute": 150}, "2026-10-25T00:00", "2026-10-25T02:30"),
        ({"start": "sunset", "offset": 10}, "2026-12-25T12:00", "2026-12-25T16:06"),
        ({"start": "sunrise", "earliest": 420}, "2026-06-21T00:00", "2026-06-21T07:00"),
        ({"start": "sunset", "latest": 1260}, "2026-06-21T12:00", "2026-06-21T21:00"),
    ],
)
def test_the_next_time(fields: dict[str, Any], after: str, expected: str) -> None:
    assert next_run(schedule(**fields), at(after), BERLIN) == at(expected)


def test_the_hour_that_exists_twice_counts_once() -> None:
    first = datetime(2026, 10, 25, 0, 30, tzinfo=UTC)
    nightly = schedule(minute=150)
    assert is_due(nightly, first - timedelta(minutes=1), first, BERLIN)
    second = first + timedelta(hours=1)
    assert not is_due(nightly, second - timedelta(minutes=1), second, BERLIN)


def test_nothing_runs_without_a_position_or_while_off() -> None:
    assert next_run(schedule(start="sunrise"), utcnow(), Place()) is None
    assert next_run(schedule(enabled=False), utcnow(), BERLIN) is None


def test_missed_moments_stay_missed() -> None:
    morning = schedule(minute=7 * 60)
    now = at("2026-12-25T07:00")
    assert is_due(morning, now - timedelta(minutes=1), now, BERLIN)
    assert not is_due(morning, now, now + timedelta(minutes=1), BERLIN)
    assert not is_due(morning, now - timedelta(hours=1), now + timedelta(minutes=6), BERLIN)


SCHEDULES = "/api/admin/schedules"


def body(device: dict[str, Any], slot: str = "switch", value: Any = True) -> dict[str, Any]:
    return {
        "name": "Abends",
        "days": DAILY,
        "start": "time",
        "minute": 17 * 60,
        "actions": [{"device_id": device["id"], "slot": slot, "value": value}],
    }


def check(app: FastAPI, client: TestClient, *moments: datetime) -> None:
    scheduler = Scheduler(app.state.engine, app.state.live)
    scheduler._last = moments[0]
    assert client.portal
    for moment in moments[1:]:
        client.portal.call(scheduler.check, moment)


def test_it_sends_once_and_writes_the_log(house: House, app: FastAPI) -> None:
    light = house.device(house.kitchen)
    made = house.admin.post(SCHEDULES, json=body(light))
    assert made.status_code == 201, made.text
    assert made.json()["next_run"]
    evening = at("2026-12-28T17:00")
    minute = timedelta(minutes=1)
    check(app, house.admin, evening - minute, evening, evening + minute, evening)
    (entry,) = entries(house.admin)
    assert (entry["who"], entry["source"]) == ("Abends", "schedule")
    assert (entry["device"], entry["value"], entry["error"]) == ("Deckenlicht", True, None)
    (listed,) = house.admin.get(SCHEDULES).json()["schedules"]
    assert listed["last_run_at"]
    assert listed["last_error"] is None


def test_without_a_connection_it_is_refused_and_not_repeated(house: House, app: FastAPI) -> None:
    house.admin.post(SCHEDULES, json=body(house.device(house.kitchen)))
    act(house.admin, "interrupt")
    evening = at("2026-12-28T17:00")
    minute = timedelta(minutes=1)
    check(app, house.admin, evening - minute, evening)
    act(house.admin, "restore")
    check(app, house.admin, evening, evening + minute)
    assert [entry["error"] for entry in entries(house.admin)] == ["not_connected"]
    assert house.admin.get(SCHEDULES).json()["schedules"][0]["last_error"] == "not_connected"


def test_a_clock_set_back_does_not_stop_everything(house: House, app: FastAPI) -> None:
    house.admin.post(SCHEDULES, json=body(house.device(house.kitchen)))
    evening = at("2026-12-28T17:00")
    check(app, house.admin, evening + timedelta(days=300), evening - timedelta(minutes=1), evening)
    assert len(entries(house.admin)) == 1


def test_run_now_switch_off_and_changed_devices(house: House, app: FastAPI) -> None:
    light = house.device(house.kitchen)
    made = house.admin.post(SCHEDULES, json=body(light)).json()
    path = f"{SCHEDULES}/{made['id']}"
    assert house.admin.post(f"{path}/run").json() == {"error": None}
    assert len(entries(house.admin)) == 1

    assert house.admin.put(f"{path}/enabled", json={"enabled": False}).status_code == 204
    evening = at("2026-12-28T17:00")
    check(app, house.admin, evening - timedelta(minutes=1), evening)
    assert len(entries(house.admin)) == 1

    slots = {"switch_status": light["slots"]["switch_status"]}
    changed = {**light, "slots": slots}
    assert house.admin.put(f"/api/admin/devices/{light['id']}", json=changed).status_code == 200
    assert house.admin.post(f"{path}/run").json() == {"error": "device_changed"}
    assert house.admin.delete(f"/api/admin/devices/{light['id']}").status_code == 204
    assert house.admin.get(SCHEDULES).json()["schedules"][0]["actions"] == []
    assert house.admin.delete(path).status_code == 204
    assert house.admin.get(SCHEDULES).json()["schedules"] == []


def test_what_is_refused(house: House, make_client: MakeClient) -> None:
    light = house.device(house.kitchen)
    good = body(light)
    for bad in (
        {**good, "days": []},
        {**good, "days": [7]},
        {**good, "minute": 1440},
        {**good, "actions": []},
        body(light, "switch_status"),
        body(light, "switch", "on"),
        body(house.device(house.living), "brightness", 101),
        body({"id": 999_999}),
    ):
        assert house.admin.post(SCHEDULES, json=bad).status_code == 422
    sunset = {**good, "start": "sunset"}
    refused = house.admin.post(SCHEDULES, json=sunset)
    assert refused.json() == {"detail": "place_missing"}

    house.user({house.view(spaces=[house.kitchen]): True})
    mia = sign_in(make_client())
    for method, path in (
        ("GET", SCHEDULES),
        ("POST", SCHEDULES),
        ("PUT", f"{SCHEDULES}/1"),
        ("PUT", f"{SCHEDULES}/1/enabled"),
        ("DELETE", f"{SCHEDULES}/1"),
        ("POST", f"{SCHEDULES}/1/run"),
        ("PUT", "/api/admin/place"),
    ):
        assert mia.request(method, path, json={}).status_code == 403


def test_the_admin_sets_time_zone_and_position(house: House) -> None:
    where = "/api/admin/place"
    for bad in (
        {"timezone": "Europe/Atlantis"},
        {"timezone": "../../etc/passwd"},
        {"timezone": "Europe/Berlin", "latitude": 52},
        {"timezone": "Europe/Berlin", "latitude": 152, "longitude": 13},
    ):
        assert house.admin.put(where, json=bad).status_code == 422
    good = {"timezone": "Europe/Vienna", "latitude": 48.2, "longitude": 16.37}
    saved = house.admin.put(where, json=good).json()
    assert saved["sunrise"] < saved["sunset"]
    assert house.admin.get("/api/session").json()["timezone"] == "Europe/Vienna"
    sunset = {**body(house.device(house.kitchen)), "start": "sunset", "offset": -15}
    made = house.admin.post(SCHEDULES, json=sunset)
    assert made.status_code == 201
    assert made.json()["next_run"]
