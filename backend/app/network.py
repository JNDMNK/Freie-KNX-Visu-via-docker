"""Decides who is calling. Forwarded headers count only when a trusted proxy sent them."""

import ipaddress
from dataclasses import dataclass
from urllib.parse import urlsplit

from starlette.requests import HTTPConnection

from .config import Settings

FORWARDED_HEADERS = (
    "forwarded",
    "via",
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "x-forwarded-scheme",
    "x-real-ip",
)

# Spelled out, because ipaddress.is_private also covers ranges that are not a home network.
LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(net)
    for net in (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)


@dataclass(frozen=True)
class Client:
    ip: str
    is_https: bool
    via_proxy: bool

    @property
    def is_local(self) -> bool:
        """True only for direct connections from a private network.

        A reverse proxy also has a private address, so anything it forwarded is
        treated as external, whether or not the proxy is trusted.
        """
        if self.via_proxy:
            return False
        address = parse_address(self.ip)
        return address is not None and any(address in net for net in LOCAL_NETWORKS)


def parse_address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return address.ipv4_mapped
    return address


def is_same_origin(connection: HTTPConnection) -> bool:
    """False when another website caused the request. Programs send no Origin at all."""
    origin = connection.headers.get("origin")
    return origin is None or urlsplit(origin).hostname == connection.url.hostname


def is_trusted(ip: str, settings: Settings) -> bool:
    address = parse_address(ip)
    return address is not None and any(address in net for net in settings.trusted_proxies)


def identify_client(connection: HTTPConnection, settings: Settings) -> Client:
    peer = connection.client.host if connection.client else ""
    is_https = connection.url.scheme in ("https", "wss")
    via_proxy = any(name in connection.headers for name in FORWARDED_HEADERS)

    if not via_proxy or not is_trusted(peer, settings):
        return Client(peer, is_https, via_proxy)

    # Walk from the nearest hop outwards; the first untrusted one is the client.
    ip = peer
    for hop in reversed(connection.headers.get("x-forwarded-for", "").split(",")):
        if parse_address(hop) is None:
            break
        ip = hop.strip()
        if not is_trusted(ip, settings):
            break
    is_https = connection.headers.get("x-forwarded-proto", "").strip().lower() == "https"
    return Client(ip, is_https, via_proxy)
