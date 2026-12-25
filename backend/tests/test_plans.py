import io
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session as DbSession

from app.models import User
from app.security import hash_password

from .conftest import PASSWORD, MakeClient

PLANS = "/api/admin/plans"


def picture(width: int = 200, height: int = 100, kind: str = "PNG", **options: Any) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, kind, **options)
    return out.getvalue()


def add_plan(client: TestClient, name: str = "Erdgeschoss") -> dict[str, Any]:
    response = client.post(f"{PLANS}/image", params={"name": name}, content=picture())
    assert response.status_code == 201, response.text
    plan: dict[str, Any] = response.json()
    return plan


def add_device(client: TestClient, **more: Any) -> int:
    client.put("/api/admin/simulator", json={"enabled": True})
    device = client.get("/api/admin/suggestions").json()[0]
    return int(client.post("/api/admin/devices", json=[{**device, **more}]).json()[0]["id"])


def plans_at_home(client: TestClient) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = client.get("/api/home").json()["plans"]
    return plans


def test_a_plan_is_drafted_and_published(admin: TestClient) -> None:
    device = add_device(admin)
    plan = add_plan(admin)
    assert (plan["width"], plan["height"], plan["published"]) == (200, 100, False)
    assert plans_at_home(admin) == []

    symbol = {"id": "a", "device_id": device, "x": 0.25, "y": 0.5}
    url = f"{PLANS}/{plan['id']}"
    draft = admin.put(f"{url}/draft", json={"symbols": [symbol]}).json()
    assert (draft["symbols"][0]["size"], draft["changed"]) == (0.05, True)
    assert plans_at_home(admin) == []

    assert admin.post(f"{url}/publish").json()["changed"] is False
    (shown,) = plans_at_home(admin)
    assert (shown["symbols"][0]["device_id"], shown["symbols"][0]["x"]) == (device, 0.25)

    admin.put(f"{url}/draft", json={"symbols": []})
    assert len(plans_at_home(admin)[0]["symbols"]) == 1  # users still see the published one
    assert len(admin.post(f"{url}/discard").json()["symbols"]) == 1

    # A new picture keeps the symbols.
    changed = admin.put(f"{url}/image", content=picture(400, 400)).json()
    assert (changed["width"], len(changed["symbols"])) == (400, 1)

    space = admin.post("/api/admin/spaces", json={"name": "EG", "kind": "floor"}).json()["id"]
    body = {"name": "EG", "space_id": space}
    assert admin.put(url, json=body).json()["space_id"] == space
    assert admin.put(url, json={**body, "space_id": 999}).status_code == 422

    admin.delete(f"/api/admin/devices/{device}")
    assert plans_at_home(admin)[0]["symbols"] == []
    assert admin.delete(url).status_code == 204
    assert admin.get(PLANS).json() == []


def test_symbols_lead_only_to_what_is_shown(admin: TestClient) -> None:
    hidden = add_device(admin, hidden=True)
    first, second = add_plan(admin, "EG"), add_plan(admin, "OG")
    symbols = [
        {"id": "a", "device_id": hidden, "x": 0, "y": 0},
        {"id": "b", "plan_id": second["id"], "x": 0, "y": 0},
    ]
    admin.put(f"{PLANS}/{first['id']}/draft", json={"symbols": symbols})
    admin.post(f"{PLANS}/{first['id']}/publish")
    assert plans_at_home(admin)[0]["symbols"] == []  # the second plan is not published
    admin.post(f"{PLANS}/{second['id']}/publish")
    assert [item["id"] for item in plans_at_home(admin)[0]["symbols"]] == ["b"]

    admin.put(f"{PLANS}/order", json={"ids": [second["id"], first["id"]]})
    assert [plan["name"] for plan in plans_at_home(admin)] == ["OG", "EG"]


@pytest.mark.parametrize(
    "change",
    [
        {"x": 1.2},
        {"size": 0},
        {"rotation": 360},
        {"color_on": "red;background:url(x)"},
        {"plan_id": 1},
        {"device_id": None},
        {"onclick": "x"},
    ],
)
def test_wrong_symbols_are_refused(admin: TestClient, change: dict[str, Any]) -> None:
    plan = add_plan(admin)
    symbol = {"id": "a", "device_id": 1, "x": 0.5, "y": 0.5} | change
    url = f"{PLANS}/{plan['id']}/draft"
    assert admin.put(url, json={"symbols": [symbol]}).status_code == 422


def test_pictures_are_written_anew(admin: TestClient) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # turned by 90 degrees
    exif[0x010E] = "geheim"
    photo = picture(300, 100, "JPEG", exif=exif) + b"<script>"
    plan = admin.post(f"{PLANS}/image", params={"name": "Foto"}, content=photo).json()
    assert (plan["width"], plan["height"]) == (100, 300)
    image = admin.get(plan["image"])
    assert image.headers["content-type"] == "image/jpeg"
    assert b"geheim" not in image.content and b"<script>" not in image.content
    again = admin.get(plan["image"], headers={"If-None-Match": image.headers["etag"]})
    assert again.status_code == 304

    large = admin.post(f"{PLANS}/image", params={"name": "Groß"}, content=picture(5000, 2500))
    assert (large.json()["width"], large.json()["height"]) == (4096, 2048)


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
        b"%PDF-1.7",
        picture()[:60],
        picture(kind="GIF"),
        picture(20_000, 20_000),  # tiny file, huge picture
    ],
)
def test_other_files_are_refused(admin: TestClient, content: bytes) -> None:
    response = admin.post(f"{PLANS}/image", params={"name": "x"}, content=content)
    assert (response.status_code, response.json()["detail"]) == (422, "image_invalid")


def test_others_see_and_change_nothing(
    admin: TestClient, app: FastAPI, make_client: MakeClient
) -> None:
    plan = add_plan(admin)
    admin.post(f"{PLANS}/{plan['id']}/publish")
    with DbSession(app.state.engine) as db:
        db.add(User(username="Gast", password_hash=hash_password(PASSWORD), role="user"))
        db.commit()
    guest = make_client()
    assert guest.get(plan["image"]).status_code == 401
    guest.post("/api/login", json={"username": "Gast", "password": PASSWORD})
    assert guest.get(plan["image"]).status_code == 404
    assert plans_at_home(guest) == []
    for method, path in (
        ("GET", ""),
        ("POST", "/image?name=x"),
        ("PUT", "/order"),
        ("PUT", "/1"),
        ("PUT", "/1/image"),
        ("PUT", "/1/draft"),
        ("POST", "/1/publish"),
        ("POST", "/1/discard"),
        ("DELETE", "/1"),
    ):
        assert guest.request(method, f"{PLANS}{path}").status_code == 403
