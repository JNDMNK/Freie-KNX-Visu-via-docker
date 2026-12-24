import ipaddress
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PASSWORD = "correct horse battery"
PROXY_IP = "172.18.0.5"

type MakeClient = Callable[..., TestClient]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<title>app</title>")
    return Settings(
        data_dir=tmp_path / "data",
        static_dir=static,
        version="0.1.0",
        trusted_proxies=(ipaddress.ip_network(PROXY_IP),),
        update_check_loop=False,
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def make_client(app: FastAPI) -> Iterator[MakeClient]:
    """Clients with their own address and cookies on one running app."""
    with TestClient(app) as running:

        def make(ip: str = "192.168.1.20", csrf: bool = True) -> TestClient:
            client = TestClient(app, base_url="http://192.168.1.10:3004", client=(ip, 50000))
            # One event loop for all, as in the real server: live connections share the hub.
            client.portal = running.portal
            if csrf:
                client.headers["X-KNX-Visu"] = "1"
            return client

        yield make


@pytest.fixture
def client(make_client: MakeClient) -> TestClient:
    return make_client()


@pytest.fixture
def admin(make_client: MakeClient) -> TestClient:
    client = make_client()
    response = client.post("/api/setup", json={"username": "Jan", "password": PASSWORD})
    assert response.status_code == 201
    return client
