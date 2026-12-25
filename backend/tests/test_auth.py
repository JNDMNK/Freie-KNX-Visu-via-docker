from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app.models import Session, User, utcnow
from app.security import LoginLimiter

from .conftest import PASSWORD, PROXY_IP, MakeClient

ADMIN_ROUTES = [
    ("GET", "/api/admin/updates"),
    ("PUT", "/api/admin/updates"),
    ("POST", "/api/admin/updates/check"),
    ("GET", "/api/admin/panel-tests"),
]


def test_setup_creates_admin_and_signs_in(client: TestClient) -> None:
    assert client.get("/api/session").json() == {
        "setup_required": True,
        "user": None,
        "version": None,
        "timezone": None,
    }
    response = client.post("/api/setup", json={"username": " Jan ", "password": PASSWORD})
    assert response.status_code == 201
    state = client.get("/api/session").json()
    assert state["user"] == {"username": "Jan", "role": "admin"}
    assert state["version"] == "0.1.0"
    assert state["timezone"] == "Europe/Berlin"


def test_setup_works_only_once(admin: TestClient, make_client: MakeClient) -> None:
    response = make_client().post("/api/setup", json={"username": "eve", "password": PASSWORD})
    assert response.status_code == 409


def test_parallel_setup_creates_one_admin(app: FastAPI, make_client: MakeClient) -> None:
    clients = [make_client() for _ in range(6)]
    with ThreadPoolExecutor(6) as pool:
        codes = list(
            pool.map(
                lambda pair: (
                    pair[1]
                    .post("/api/setup", json={"username": f"u{pair[0]}", "password": PASSWORD})
                    .status_code
                ),
                enumerate(clients),
            )
        )
    assert sorted(codes) == [201] + [409] * 5
    with DbSession(app.state.engine) as db:
        assert len(db.scalars(select(User)).all()) == 1


def test_setup_is_refused_from_outside(make_client: MakeClient) -> None:
    body = {"username": "eve", "password": PASSWORD}
    assert make_client("203.0.113.9").post("/api/setup", json=body).status_code == 403
    proxied = make_client(PROXY_IP).post(
        "/api/setup", json=body, headers={"X-Forwarded-For": "192.168.1.20"}
    )
    assert proxied.status_code == 403


def test_setup_refuses_short_password(client: TestClient) -> None:
    response = client.post("/api/setup", json={"username": "Jan", "password": "short"})
    assert response.status_code == 422


def test_login_logout(admin: TestClient, make_client: MakeClient) -> None:
    client = make_client()
    # User names are not case-sensitive, passwords are.
    assert (
        client.post("/api/login", json={"username": "JAN", "password": PASSWORD}).status_code == 200
    )
    token = client.cookies["knxvisu_local"]
    assert client.post("/api/logout").status_code == 204
    client.cookies.set("knxvisu_local", token)
    assert client.get("/api/session").json()["user"] is None


@pytest.mark.parametrize("name", ["Jan", "nobody"])
def test_wrong_login_gives_same_answer(
    admin: TestClient, make_client: MakeClient, name: str
) -> None:
    response = make_client().post("/api/login", json={"username": name, "password": "wrong"})
    assert (response.status_code, response.json()) == (401, {"detail": "invalid_credentials"})


def test_login_attempts_are_limited(admin: TestClient, make_client: MakeClient) -> None:
    client = make_client()
    wrong = {"username": "Jan", "password": "wrong"}
    codes = [client.post("/api/login", json=wrong).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    blocked = client.post("/api/login", json={"username": "jan", "password": PASSWORD})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    # Someone else guessing must not lock Jan out on another device.
    other = make_client("192.168.1.30")
    assert (
        other.post("/api/login", json={"username": "Jan", "password": PASSWORD}).status_code == 200
    )


def test_limiter_forgets_after_window() -> None:
    now = [0.0]
    limiter = LoginLimiter(max_failures=2, window_seconds=60, clock=lambda: now[0])
    limiter.record_failure("a")
    now[0] = 30
    limiter.record_failure("a")
    assert limiter.retry_after("a") == 31
    now[0] = 61
    assert limiter.retry_after("a") == 0


def test_expired_session_is_rejected(app: FastAPI, admin: TestClient) -> None:
    with DbSession(app.state.engine) as db:
        db.execute(update(Session).values(expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()
    assert admin.get("/api/admin/updates").status_code == 401


@pytest.mark.parametrize(("method", "path"), ADMIN_ROUTES)
def test_admin_routes_need_an_admin(
    app: FastAPI, admin: TestClient, make_client: MakeClient, method: str, path: str
) -> None:
    assert make_client().request(method, path, json={"enabled": True}).status_code == 401
    with DbSession(app.state.engine) as db:
        db.execute(update(User).values(role="user"))
        db.commit()
    assert admin.request(method, path, json={"enabled": True}).status_code == 403


def test_cookie_flags_over_http_and_https(admin: TestClient, make_client: MakeClient) -> None:
    settings = {"admins_need_code": False}
    assert admin.put("/api/admin/access", json=settings).status_code == 200
    body = {"username": "Jan", "password": PASSWORD}
    local = make_client().post("/api/login", json=body).headers["set-cookie"].lower()
    assert "httponly" in local
    assert "samesite=lax" in local
    assert "secure" not in local

    forwarded = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"}
    secure = make_client(PROXY_IP).post("/api/login", json=body, headers=forwarded)
    assert secure.headers["set-cookie"].startswith("__Host-knxvisu=")
    assert "secure" in secure.headers["set-cookie"].lower()


def test_cross_site_requests_are_refused(make_client: MakeClient) -> None:
    body = {"username": "Jan", "password": PASSWORD}
    without_header = make_client(csrf=False).post("/api/setup", json=body)
    assert without_header.json() == {"detail": "missing_csrf_header"}
    foreign = make_client().post("/api/setup", json=body, headers={"Origin": "http://evil.test"})
    assert foreign.json() == {"detail": "wrong_origin"}
    same = make_client().post(
        "/api/setup", json=body, headers={"Origin": "http://192.168.1.10:3004"}
    )
    assert same.status_code == 201


def test_large_bodies_are_refused(client: TestClient) -> None:
    response = client.post("/api/login", content=b"x" * 70_000)
    assert response.status_code == 413
