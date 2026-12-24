import asyncio
from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

from app import cli, update_check
from app.config import REPO_ROOT, Settings, load_settings
from app.models import Setting, utcnow
from app.security import verify_password

from .conftest import PASSWORD, MakeClient


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_version_has_one_source() -> None:
    expected = (REPO_ROOT / "version.txt").read_text().strip()
    assert load_settings().version == expected
    assert update_check.parse_version(expected)


def test_frontend_routes(client: TestClient, settings: Settings) -> None:
    (settings.data_dir / "secret.txt").write_text("secret")
    assert "<title>app</title>" in client.get("/raeume/kueche").text
    assert "secret" not in client.get("/..%2fdata%2fsecret.txt").text
    assert client.get("/api/missing").status_code == 404
    assert client.get("/panel/missing").status_code == 404


def test_security_headers(client: TestClient) -> None:
    app_page = client.get("/")
    assert "frame-ancestors 'self'" in app_page.headers["content-security-policy"]
    assert app_page.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors" not in client.get("/panel/test").headers["content-security-policy"]


@pytest.mark.parametrize(
    ("latest", "current", "newer"),
    [
        ("0.1.1", "0.1.0", True),
        ("v0.10.0", "0.9.0", True),
        ("0.1.0", "0.1.0", False),
        ("0.0.9", "0.1.0", False),
        (None, "0.1.0", False),
        ("nightly", "0.1.0", False),
    ],
)
def test_version_comparison(latest: str | None, current: str, newer: bool) -> None:
    assert update_check.is_newer(latest, current) is newer


def _check(app: FastAPI, release: httpx.Response, scan: str = "active") -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/weekly.yml"):
            return httpx.Response(200, json={"state": scan})
        return release

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            await update_check.check_now(app.state.engine, http)

    asyncio.run(run())
    return seen


def test_update_is_shown_to_admin(app: FastAPI, admin: TestClient) -> None:
    release = {"tag_name": "v0.2.0", "body": "Neu", "html_url": "javascript:alert(1)"}
    for request in _check(app, httpx.Response(200, json=release)):
        assert request.content == b""
        assert not request.url.query
    status = admin.get("/api/admin/updates").json()
    assert status["update_available"] is True
    assert status["notes"] == "Neu"
    assert status["release_url"].startswith("https://github.com/")
    assert status["scan_active"] is True

    _check(app, httpx.Response(500))
    status = admin.get("/api/admin/updates").json()
    assert (status["error"], status["latest_version"]) == ("unreachable", "0.2.0")


def test_disabled_security_scan_is_reported(app: FastAPI, admin: TestClient) -> None:
    _check(app, httpx.Response(404), scan="disabled_inactivity")
    assert admin.get("/api/admin/updates").json()["scan_active"] is False


def test_no_release_yet_is_not_an_error(app: FastAPI, admin: TestClient) -> None:
    _check(app, httpx.Response(404))
    status = admin.get("/api/admin/updates").json()
    assert (status["error"], status["update_available"]) == (None, False)


def test_update_check_runs_weekly_and_can_be_disabled(app: FastAPI, admin: TestClient) -> None:
    engine = app.state.engine
    assert update_check.is_due(engine)
    _check(app, httpx.Response(404))
    assert not update_check.is_due(engine)
    with DbSession(engine) as db:
        old = (utcnow() - timedelta(days=8)).isoformat()
        db.merge(Setting(key=update_check.STATE_KEY, value={"checked_at": old}))
        db.commit()
    assert update_check.is_due(engine)
    assert admin.put("/api/admin/updates", json={"enabled": False}).json()["enabled"] is False
    assert not update_check.is_due(engine)


def test_password_reset_ends_sessions(
    app: FastAPI,
    admin: TestClient,
    make_client: MakeClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: "a brand new password")
    assert cli.reset_password("missing") == 1
    assert cli.reset_password("jan") == 0
    assert admin.get("/api/admin/updates").status_code == 401
    login = make_client().post(
        "/api/login", json={"username": "Jan", "password": "a brand new password"}
    )
    assert login.status_code == 200
    old = make_client().post("/api/login", json={"username": "Jan", "password": PASSWORD})
    assert old.status_code == 401
    assert not verify_password(None, "anything")
