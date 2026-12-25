"""Backup and restore, on the same installation and on a new one with another key."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.websockets import WebSocketDisconnect

from app import backup
from app.config import Settings
from app.main import create_app
from app.models import DriverInstance, User
from app.secret_box import SecretBox

from .conftest import PASSWORD, MakeClient
from .test_live import LIVE, enable, snapshot

BACKUPS = "/api/admin/backups"
FILE_PASSWORD = "Datei für später"


def download(client: TestClient) -> bytes:
    body = {"password": PASSWORD, "file_password": FILE_PASSWORD}
    response = client.post(BACKUPS, json=body)
    assert response.status_code == 200, response.text
    assert response.headers["Content-Disposition"].endswith('.knxvisu"')
    content: bytes = response.content
    return content


def upload(
    client: TestClient, content: bytes, file_password: str = FILE_PASSWORD, own: str = PASSWORD
) -> Response:
    headers = {"X-Password": quote(own), "X-File-Password": quote(file_password)}
    response: Response = client.post(f"{BACKUPS}/upload", content=content, headers=headers)
    return response


def rooms(client: TestClient) -> list[str]:
    return [space["name"] for space in client.get("/api/admin/rooms").json()["spaces"]]


def sign_in(client: TestClient) -> None:
    body = {"username": "Jan", "password": PASSWORD}
    assert client.post("/api/login", json=body).status_code == 200


def test_going_back_to_an_earlier_state(admin: TestClient, settings: Settings) -> None:
    enable(admin)
    admin.post("/api/admin/spaces", json={"name": "Küche", "kind": "room"})
    content = download(admin)
    assert "Küche".encode() not in content  # nothing readable without the password
    admin.post("/api/admin/spaces", json={"name": "Bad", "kind": "room"})

    with admin.websocket_connect(LIVE) as socket:
        snapshot(socket)
        assert upload(admin, content).status_code == 204
        with pytest.raises(WebSocketDisconnect):
            while True:
                socket.receive_json()
    assert admin.get("/api/home").status_code == 401  # everybody signs in again
    sign_in(admin)
    assert rooms(admin) == ["Küche"]
    with admin.websocket_connect(LIVE) as socket:
        assert snapshot(socket)  # the simulator runs again

    (kept,) = admin.get(BACKUPS).json()
    assert kept["reason"] == "restore"
    body = {"password": PASSWORD, "name": kept["name"]}
    assert admin.post(f"{BACKUPS}/restore", json=body).status_code == 204
    sign_in(admin)
    assert rooms(admin) == ["Küche", "Bad"]
    assert not list(settings.data_dir.glob("restore-*"))
    assert not list(settings.data_dir.glob("export-*"))


def test_moving_to_a_new_server(admin: TestClient, app: FastAPI, settings: Settings) -> None:
    box: SecretBox = app.state.secret_box
    with DbSession(app.state.engine) as db:
        db.scalars(select(User)).one().totp_secret = box.seal({"secret": "ABC"})
        db.add(
            DriverInstance(
                type="knx", name="KNX", enabled=False, config={}, secrets=box.seal({"p": "x"})
            )
        )
        db.commit()
    content = download(admin)

    other = replace(settings, data_dir=settings.data_dir.parent / "new")
    new_app = create_app(other)
    with TestClient(new_app, base_url="http://192.168.1.10", client=("192.168.1.20", 1)) as client:
        client.headers["X-KNX-Visu"] = "1"
        headers = {"X-File-Password": quote(FILE_PASSWORD)}
        first = "/api/setup/restore"
        wrong = client.post(first, content=content, headers={"X-File-Password": "falsch"})
        assert wrong.json()["detail"] == "backup_password_wrong"
        assert client.get("/api/session").json()["setup_required"]
        assert client.post(first, content=content, headers=headers).status_code == 204
        assert not client.get("/api/session").json()["setup_required"]
        assert client.post(first, content=content, headers=headers).status_code == 409
        new_box: SecretBox = new_app.state.secret_box
        assert new_box.key != box.key
        with DbSession(new_app.state.engine) as db:
            assert new_box.open(db.scalars(select(User.totp_secret)).one()) == {"secret": "ABC"}
            assert new_box.open(db.scalars(select(DriverInstance.secrets)).one()) == {"p": "x"}


def test_only_admins_with_their_password(admin: TestClient, make_client: MakeClient) -> None:
    content = download(admin)
    assert upload(admin, content, own="falsch").json()["detail"] == "wrong_password"
    body = {"password": "falsch", "file_password": FILE_PASSWORD}
    assert admin.post(BACKUPS, json=body).status_code == 422
    body = {"password": PASSWORD, "file_password": "kurz"}
    assert admin.post(BACKUPS, json=body).status_code == 422
    guest = make_client()
    assert guest.get(BACKUPS).status_code == 401
    assert upload(guest, content).status_code == 401
    assert make_client("203.0.113.9").post("/api/setup/restore", content=b"x").status_code == 403


def test_broken_files_change_nothing(admin: TestClient, app: FastAPI, tmp_path: Path) -> None:
    admin.post("/api/admin/spaces", json={"name": "Küche", "kind": "room"})
    content = download(admin)

    def reason(file: bytes, password: str = FILE_PASSWORD) -> str:
        response = upload(admin, file, password)
        assert response.status_code == 422
        return str(response.json()["detail"])

    assert reason(b"") == reason(b"irgendwas") == reason(content[:30]) == "backup_invalid"
    assert reason(content, "falsch") == reason(content[:-1]) == "backup_password_wrong"

    box: SecretBox = app.state.secret_box
    database, _ = backup.unpack(content, FILE_PASSWORD)
    for change, expected in (
        ("UPDATE alembic_version SET version_num = '9999'", "backup_newer"),
        ('DELETE FROM "user"', "backup_invalid"),
        ("DROP TABLE alembic_version", "backup_invalid"),
    ):
        file = tmp_path / "changed.db"
        file.write_bytes(database)
        with closing(sqlite3.connect(file)) as raw:
            raw.execute(change)
            raw.commit()
        with pytest.raises(backup.BackupInvalid, match=expected):
            backup.restore(app.state.settings, box, file.read_bytes(), box)
    missing = {"password": PASSWORD, "name": "../knx-visu.db"}
    assert admin.post(f"{BACKUPS}/restore", json=missing).json()["detail"] == "backup_missing"
    assert rooms(admin) == ["Küche"]  # still signed in, nothing changed
