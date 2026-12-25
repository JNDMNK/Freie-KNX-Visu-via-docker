"""What measuring devices reported over time."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import history
from app.history import Recorder
from app.live import Reading, ReadingState
from app.models import Datapoint, Device, DeviceBinding, History
from app.place import Place

from .conftest import MakeClient
from .test_views import House, house, sign_in

__all__ = ["house"]

ZONE = Place(timezone="Europe/Berlin").zone


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=ZONE).astimezone(UTC)


def point_named(db: DbSession, address: str) -> Datapoint:
    point = db.scalar(select(Datapoint).where(Datapoint.address == address))
    assert point
    return point


@pytest.fixture
def outside(house: House, app: FastAPI) -> tuple[int, int]:
    """A thermometer that no view shows: its id and the one of its datapoint."""
    with DbSession(app.state.engine) as db:
        point = point_named(db, "outside/temperature")
        device = db.scalar(
            select(Device).join(DeviceBinding).where(DeviceBinding.datapoint_id == point.id)
        )
        if device is None:
            device = Device(kind="temperature", name="Draußen")
            device.bindings.append(DeviceBinding(slot="value", datapoint_id=point.id))
            db.add(device)
            db.commit()
        return device.id, point.id


def show(app: FastAPI, point_id: int, value: float, state: str = "current") -> None:
    app.state.live._readings[point_id] = Reading(value, ReadingState(state), datetime.now(UTC))


def stored(app: FastAPI, point_id: int, step: int) -> list[History]:
    with DbSession(app.state.engine) as db:
        return list(
            db.scalars(
                select(History)
                .where(History.datapoint_id == point_id, History.step == step)
                .order_by(History.at)
            )
        )


def test_samples_become_steps(app: FastAPI, outside: tuple[int, int]) -> None:
    _, point = outside
    recorder = Recorder(app.state.engine, app.state.live)
    noon = at("2026-12-25T12:00")
    for minute in range(20):
        # Half of the time 10 degrees and then 20: reported once, but counted by time.
        show(app, point, 10 if minute < 5 else 20)
        recorder.sample(noon + timedelta(minutes=minute))
    fine = stored(app, point, 10)
    assert [(row.at, row.low, row.high, row.total / row.samples) for row in fine] == [
        (noon, 10, 20, 15)
    ]
    recorder.save()
    assert len(stored(app, point, 10)) == 2
    (hour,) = stored(app, point, 60)
    assert (hour.samples, hour.total / hour.samples, hour.last) == (20, 17.5, 20)


def test_a_restart_goes_on_in_the_same_step(app: FastAPI, outside: tuple[int, int]) -> None:
    _, point = outside
    for value in (10, 20):
        recorder = Recorder(app.state.engine, app.state.live)
        show(app, point, value)
        recorder.sample(at("2026-12-25T12:01"))
        recorder.save()
    (row,) = stored(app, point, 10)
    assert (row.samples, row.low, row.high, row.total) == (2, 10, 20, 30)


def test_uncertain_values_are_not_recorded(app: FastAPI, outside: tuple[int, int]) -> None:
    _, point = outside
    recorder = Recorder(app.state.engine, app.state.live)
    show(app, point, 10, "stale")
    recorder.sample(at("2026-12-25T12:01"))
    recorder.save()
    assert stored(app, point, 10) == []


def test_only_hours_are_kept_for_good(app: FastAPI, outside: tuple[int, int]) -> None:
    device_id, point = outside
    recorder = Recorder(app.state.engine, app.state.live)
    for moment in ("2026-10-01T12:00", "2026-12-25T12:00"):
        show(app, point, 10)
        recorder.sample(at(moment))
        recorder.save()
    assert len(stored(app, point, 10)) == 1
    assert len(stored(app, point, 60)) == 2
    with DbSession(app.state.engine) as db:
        device, datapoint = db.get(Device, device_id), db.get(Datapoint, point)
        assert device
        assert datapoint
        old = history.curve(db, device, datapoint, "day", date(2026, 10, 1), ZONE)
    assert (old.step, len(old.moments)) == (60, 1)


def test_another_data_type_starts_anew(app: FastAPI, outside: tuple[int, int]) -> None:
    _, point = outside
    recorder = Recorder(app.state.engine, app.state.live)
    show(app, point, 10)
    recorder.sample(at("2026-12-25T12:01"))
    recorder.save()
    with DbSession(app.state.engine) as db:
        point_named(db, "outside/temperature").name = "Garten"
        db.commit()
        assert stored(app, point, 60)
        point_named(db, "outside/temperature").unit = "kWh"
        db.commit()
    assert stored(app, point, 60) == []


def fill(app: FastAPI, point: int, readings: dict[str, float]) -> None:
    with DbSession(app.state.engine) as db:
        for text, value in readings.items():
            db.add(
                History(
                    datapoint_id=point,
                    step=60,
                    at=at(text),
                    low=value - 1,
                    high=value,
                    total=value,
                    samples=1,
                    last=value,
                )
            )
        db.commit()


def as_meter(app: FastAPI, device_id: int, point: int) -> None:
    with DbSession(app.state.engine) as db:
        device, datapoint = db.get(Device, device_id), db.get(Datapoint, point)
        assert device
        assert datapoint
        device.kind, datapoint.unit = "meter", "kWh"
        db.commit()


def read(client: TestClient, device_id: int, span: str, day: str) -> dict[str, Any]:
    response = client.get(f"/api/devices/{device_id}/history?span={span}&day={day}")
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def test_a_meter_shows_what_was_used(
    admin: TestClient, app: FastAPI, outside: tuple[int, int]
) -> None:
    device, point = outside
    as_meter(app, device, point)
    readings = {
        "2026-11-30T23:00": 100.0,
        "2026-12-21T10:00": 103.0,
        "2026-12-21T11:00": 104.0,
        "2026-12-23T00:00": 110.0,
        "2026-12-24T00:00": 5.0,  # a new meter
    }
    fill(app, point, readings)
    day = read(admin, device, "day", "2026-12-21")
    assert day["counted"]
    assert len(day["moments"]) == 24
    assert [m["value"] for m in day["moments"]][9:13] == [None, 3, 1, None]
    week = read(admin, device, "week", "2026-12-25")
    assert [m["value"] for m in week["moments"]] == [4, None, 6, 1, None, None, None]
    year = read(admin, device, "year", "2026-01-01")
    assert [m["value"] for m in year["moments"]][9:] == [None, 1, 11]


def test_a_year_has_one_average_for_each_day(
    admin: TestClient, app: FastAPI, outside: tuple[int, int]
) -> None:
    device, point = outside
    fill(app, point, {"2026-07-01T00:00": 10, "2026-07-01T23:00": 20, "2026-07-02T00:00": 30})
    year = read(admin, device, "year", "2026-12-25")
    assert [(m["value"], m["low"], m["high"]) for m in year["moments"]] == [
        (15, 9, 20),
        (30, 29, 30),
    ]
    assert year["since"] == "2026-06-30T22:00:00Z"


def test_the_day_when_the_clocks_change(
    admin: TestClient, app: FastAPI, outside: tuple[int, int]
) -> None:
    device, point = outside
    as_meter(app, device, point)
    assert len(read(admin, device, "day", "2026-03-29")["moments"]) == 23
    assert len(read(admin, device, "day", "2026-10-25")["moments"]) == 25


def test_only_for_those_who_may_see_the_device(
    house: House, admin: TestClient, make_client: MakeClient, outside: tuple[int, int]
) -> None:
    device, _ = outside
    house.user({house.view(spaces=[house.kitchen]): True})
    path = f"/api/devices/{device}/history"
    assert admin.get(path).status_code == 200
    assert admin.get("/api/devices/9999/history").status_code == 404
    assert admin.get(f"{path}?day=0001-01-01").status_code == 422
    assert make_client().get(path).status_code == 401
    mia = sign_in(make_client())
    assert mia.get(path).status_code == 404
    climate = house.device(house.living, "heating")
    assert mia.get(f"/api/devices/{climate['id']}/history").status_code == 404
