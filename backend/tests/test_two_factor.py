"""Signing in with a second step, and every way out when the phone is lost."""

import time
from typing import Any

import pytest
from cryptography.hazmat.primitives.hashes import SHA1
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import cli, two_factor
from app.config import Settings

from .conftest import PASSWORD, PROXY_IP, MakeClient
from .test_views import sign_in, user_body

FORWARDED = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"}


def code_for(secret: str, offset: int = 0) -> str:
    return two_factor._totp(secret).generate(int(time.time()) + offset * 30).decode()


def enable(client: TestClient, offset: int = -1) -> tuple[str, list[str]]:
    """Uses the code of the last half minute, so the current one is still good for signing in."""
    start = client.post("/api/two-factor/start").json()
    assert start["picture"].startswith("data:image/svg+xml;base64,")
    secret = start["secret"]
    body = {"password": PASSWORD, "secret": secret, "code": code_for(secret, offset)}
    response = client.post("/api/two-factor", json=body)
    assert response.status_code == 200, response.text
    return secret, response.json()["codes"]


def login(client: TestClient, code: str | None = None, **headers: str) -> tuple[int, Any]:
    body = {"username": "Jan", "password": PASSWORD, "code": code}
    response = client.post("/api/login", json=body, headers=headers)
    return response.status_code, response.json().get("detail")


def test_codes_follow_the_standard() -> None:
    # The example from RFC 6238, shortened to six digits.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert two_factor.matching_step(secret, "287082", now=59) == 1
    assert two_factor.matching_step(secret, "287082", now=89) == 1
    assert two_factor.matching_step(secret, "287082", now=120) is None
    assert TOTP(b"12345678901234567890", 6, SHA1(), 30).generate(59) == b"287082"  # noqa: S303


def test_signing_in_needs_a_fresh_code(admin: TestClient, make_client: MakeClient) -> None:
    other = sign_in(make_client(), "Jan")
    secret, _ = enable(admin)
    assert other.get("/api/two-factor").status_code == 401  # signed out everywhere else
    assert admin.get("/api/two-factor").json() == {"enabled": True, "recovery_codes": 10}

    client = make_client()
    assert login(client) == (401, "code_required")
    assert client.get("/api/session").json()["user"] is None
    code = code_for(secret)
    assert login(client, code) == (200, None)
    # Somebody who watched it being typed cannot use it again.
    assert login(make_client(), code) == (401, "wrong_code")


def test_wrong_codes_are_limited_for_the_account(
    admin: TestClient, make_client: MakeClient
) -> None:
    secret, _ = enable(admin)
    answers = [login(make_client(f"192.168.1.{n}"), "000000")[1] for n in range(30, 36)]
    assert answers == ["wrong_code"] * 5 + ["too_many_attempts"]
    assert login(make_client("192.168.1.50"), code_for(secret))[0] == 429


def test_recovery_codes_work_once(admin: TestClient, make_client: MakeClient) -> None:
    _, codes = enable(admin)
    assert len(set(codes)) == 10
    assert login(make_client(), codes[0].upper()) == (200, None)
    assert login(make_client(), codes[0]) == (401, "wrong_code")
    assert admin.get("/api/two-factor").json()["recovery_codes"] == 9
    new = admin.post("/api/two-factor/recovery-codes", json={"password": PASSWORD}).json()["codes"]
    assert login(make_client(), codes[1]) == (401, "wrong_code")
    assert login(make_client(), new[1]) == (200, None)


def test_changes_need_the_password(admin: TestClient, make_client: MakeClient) -> None:
    secret = admin.post("/api/two-factor/start").json()["secret"]
    wrong = {"password": "wrong", "secret": secret, "code": code_for(secret)}
    assert admin.post("/api/two-factor", json=wrong).json()["detail"] == "wrong_password"
    bad = {"password": PASSWORD, "secret": secret, "code": "12"}
    assert admin.post("/api/two-factor", json=bad).json()["detail"] == "wrong_code"
    enable(admin)
    assert admin.post("/api/two-factor/off", json={"password": "wrong"}).status_code == 422
    assert admin.post("/api/two-factor/off", json={"password": PASSWORD}).status_code == 204
    assert login(make_client()) == (200, None)


def test_the_secret_is_stored_encrypted(admin: TestClient, settings: Settings) -> None:
    secret, codes = enable(admin)
    stored = b"".join(path.read_bytes() for path in settings.data_dir.glob("knx-visu.db*"))
    assert secret.encode() not in stored
    assert codes[0].replace("-", "").encode() not in stored


def test_admins_need_it_from_outside(admin: TestClient, make_client: MakeClient) -> None:
    outside = make_client(PROXY_IP)
    assert login(outside, **FORWARDED) == (403, "two_factor_needed")
    assert login(make_client()) == (200, None)  # at home nothing changes
    secret, _ = enable(admin)
    assert login(outside, code_for(secret), **FORWARDED) == (200, None)


def test_users_may_do_without(admin: TestClient, make_client: MakeClient) -> None:
    admin.post("/api/admin/users", json={"password": PASSWORD, **user_body("Mia", {})})
    mia = make_client(PROXY_IP)
    body = {"username": "Mia", "password": PASSWORD}
    assert mia.post("/api/login", json=body, headers=FORWARDED).status_code == 200


def test_help_when_the_phone_is_lost(
    admin: TestClient, make_client: MakeClient, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    user = admin.post("/api/admin/users", json={"password": PASSWORD, **user_body("Mia", {})})
    enable(sign_in(make_client()))
    listed = {row["username"]: row["two_factor"] for row in admin.get("/api/admin/users").json()}
    assert listed == {"Jan": False, "Mia": True}
    path = f"/api/admin/users/{user.json()['id']}/two-factor"
    assert admin.delete(path).status_code == 204
    sign_in(make_client())

    enable(admin)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr("sys.argv", ["knx-visu", "reset-2fa", "jan"])
    assert cli.main() == 0
    assert login(make_client()) == (200, None)


def test_recovery_codes_survive_a_lost_key(
    app: FastAPI, admin: TestClient, make_client: MakeClient
) -> None:
    secret, codes = enable(admin)
    app.state.secret_box = type(app.state.secret_box)("another key")
    assert login(make_client(), code_for(secret)) == (401, "wrong_code")
    assert login(make_client(), codes[0]) == (200, None)
