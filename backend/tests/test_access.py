"""The way through a reverse proxy: only a confirmed one counts, and home always works."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import cli, remote_access
from app.config import Settings

from .conftest import PASSWORD, MakeClient
from .test_live import sign_in_user

ACCESS = "/api/admin/access"
NEW_PROXY = "172.17.0.9"
FORWARDED = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"}


def save(client: TestClient, **body: Any) -> int:
    settings = {"domain": "knx.example.org", "proxies": [NEW_PROXY], **body}
    status: int = client.put(ACCESS, json=settings).status_code
    return status


def test_an_unknown_proxy_is_shown_and_trusted_after_a_yes(
    admin: TestClient, make_client: MakeClient
) -> None:
    outside = make_client(NEW_PROXY)
    outside.headers.update(FORWARDED | {"Host": "knx.example.org"})
    outside.get("/api/session")
    (seen,) = admin.get(ACCESS).json()["seen"]
    assert (seen["ip"], seen["host"]) == (NEW_PROXY, "knx.example.org")

    login = {"username": "Jan", "password": PASSWORD}
    assert save(admin, admins_need_code=False) == 200
    assert admin.get(ACCESS).json()["seen"] == []
    # Now the header that says HTTPS counts, so the cookie is the protected one.
    cookie = outside.post("/api/login", json=login).headers["set-cookie"]
    assert cookie.startswith("__Host-knxvisu=")

    # Without the entry it is a stranger again. Direct access never notices.
    assert save(admin, proxies=[], admins_need_code=False) == 200
    cookie = outside.post("/api/login", json=login).headers["set-cookie"]
    assert cookie.startswith("knxvisu_local=")
    assert admin.get(ACCESS).json()["connection"] == {
        "ip": "192.168.1.20",
        "https": False,
        "via_proxy": False,
        "trusted": False,
    }


def test_settings_survive_a_restart(
    app: FastAPI, admin: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert save(admin) == 200
    remote_access.apply(app, remote_access.RemoteAccess())
    assert len(app.state.settings.trusted_proxies) == 1  # the one from the environment stays
    with TestClient(app):
        assert len(app.state.settings.trusted_proxies) == 2
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr("sys.argv", ["knx-visu", "reset-access"])
    assert cli.main() == 0
    with TestClient(app):
        assert len(app.state.settings.trusted_proxies) == 1


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        ("KNX.Example.org ", "knx.example.org"),
        ("https://knx.example.org/", "knx.example.org"),
        ("knx.müller.de", "knx.xn--mller-kva.de"),
    ],
)
def test_domains_are_cleaned(admin: TestClient, given: str, kept: str) -> None:
    assert save(admin, domain=given) == 200
    assert admin.get(ACCESS).json()["settings"]["domain"] == kept


@pytest.mark.parametrize(
    "body",
    [
        {"domain": "192.168.1.5"},
        {"domain": "knx.example.org/path"},
        {"domain": "knx.example.org:8443"},
        {"domain": "a b.de; return 200"},
        {"domain": "localhost"},
        {"proxies": ["203.0.113.9"]},
        {"proxies": ["0.0.0.0/0"]},
        {"proxies": ["proxy"]},
    ],
)
def test_wrong_entries_are_refused(admin: TestClient, body: dict[str, Any]) -> None:
    assert save(admin, **body) == 422


def test_only_admins(app: FastAPI, make_client: MakeClient, admin: TestClient) -> None:
    for client, code in ((make_client(), 401), (sign_in_user(app, make_client), 403)):
        assert client.get(ACCESS).status_code == code
        assert save(client) == code
        assert client.post(f"{ACCESS}/test").status_code == code
    assert admin.post(f"{ACCESS}/test").json()["detail"] == "domain_missing"


def test_the_probe_answers_only_the_test(app: FastAPI, client: TestClient) -> None:
    assert client.get("/api/probe/abc").status_code == 404
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("ws://192.168.1.10:3004/api/probe/abc"),
    ):
        pass
    key = app.state.probes.add()
    assert client.get(f"/api/probe/{key}").json()["probe"] == key
    with client.websocket_connect(f"ws://192.168.1.10:3004/api/probe/{key}") as socket:
        assert socket.receive_text() == key


@pytest.mark.parametrize(
    ("answer", "result"),
    [
        ({"via_proxy": False}, "no_headers"),
        ({"via_proxy": True, "trusted": False}, "untrusted"),
        ({"via_proxy": True, "trusted": True, "https": False}, "no_https"),
        (
            {"via_proxy": True, "trusted": True, "https": True, "ip": "1", "proxy": "1"},
            "no_address",
        ),
        ({"via_proxy": True, "trusted": True, "https": True, "ip": "2", "proxy": "1"}, "known"),
    ],
)
def test_what_the_proxy_forgot_has_a_name(answer: dict[str, Any], result: str) -> None:
    assert remote_access._client_check(answer).result == result


def test_an_unknown_domain_is_reported(admin: TestClient) -> None:
    assert save(admin, domain="nirgends.invalid") == 200
    (check,) = admin.post(f"{ACCESS}/test").json()
    assert (check["name"], check["ok"], check["result"]) == ("domain", False, "unknown")
