import ipaddress
from pathlib import Path

import pytest
from starlette.requests import HTTPConnection

from app.config import Settings
from app.network import Client, identify_client

SETTINGS = Settings(
    data_dir=Path(),
    static_dir=Path(),
    version="0.1.0",
    trusted_proxies=(ipaddress.ip_network("172.18.0.5"),),
)


def identify(peer: str, scheme: str = "http", **headers: str) -> Client:
    scope = {
        "type": "http",
        "scheme": scheme,
        "server": ("host", 80),
        "path": "/",
        "query_string": b"",
        "client": (peer, 1),
        "headers": [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()],
    }
    return identify_client(HTTPConnection(scope), SETTINGS)


@pytest.mark.parametrize("ip", ["192.168.1.5", "10.0.0.2", "127.0.0.1", "::ffff:192.168.1.5"])
def test_private_addresses_are_local(ip: str) -> None:
    assert identify(ip).is_local


@pytest.mark.parametrize("ip", ["203.0.113.9", "8.8.8.8", "", "testclient"])
def test_other_addresses_are_not_local(ip: str) -> None:
    assert not identify(ip).is_local


def test_untrusted_peer_cannot_forge_headers() -> None:
    client = identify("192.168.1.66", x_forwarded_for="10.0.0.1", x_forwarded_proto="https")
    assert client.ip == "192.168.1.66"
    assert not client.is_https
    assert not client.is_local


def test_trusted_proxy_reports_client() -> None:
    client = identify("172.18.0.5", x_forwarded_for="203.0.113.9", x_forwarded_proto="https")
    assert (client.ip, client.is_https, client.is_local) == ("203.0.113.9", True, False)


def test_client_cannot_prepend_a_fake_address() -> None:
    client = identify("172.18.0.5", x_forwarded_for="192.168.1.5, 203.0.113.9")
    assert client.ip == "203.0.113.9"


def test_proxied_requests_are_never_local() -> None:
    assert not identify("172.18.0.5", x_forwarded_for="192.168.1.5").is_local
    assert not identify("172.18.0.5", x_real_ip="192.168.1.5").is_local
