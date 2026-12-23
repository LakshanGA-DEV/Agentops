"""Outbound HTTP with protection against server-side request forgery.

Every user-supplied URL goes through this client. The host is resolved once, every address is checked, and the
connection is made to that checked address, so a second DNS answer cannot redirect it to an internal service.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

import httpx

from .config import get_settings
from .errors import AppError

MAX_RESPONSE_BYTES = 10_000_000


# Metadata services that sit on ordinary private addresses, so the link-local rule does not cover them.
_METADATA = {ipaddress.ip_address(a) for a in ("100.100.100.200", "fd00:ec2::254")}


class BlockedAddressError(httpx.TransportError):
    pass


def _allowed(address: str, allow_private: bool) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if isinstance(ip, ipaddress.IPv6Address) and ip.sixtofour:
        return _allowed(str(ip.sixtofour), allow_private)
    if ip in _METADATA:
        return False
    if ip.is_loopback:  # ::1 is also "reserved", so this has to come first
        return allow_private
    # Cloud metadata services live on link-local addresses; those are refused in every mode.
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return False
    return True if ip.is_global else allow_private


def resolve_checked(host: str, port: int) -> str:
    allow_private = get_settings().allow_private_endpoints
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise httpx.ConnectError(f"Could not resolve {host}") from exc
    addresses = [str(info[4][0]) for info in infos]
    if not addresses or not all(_allowed(a, allow_private) for a in addresses):
        raise BlockedAddressError(
            f"{host} points to a private or reserved address. Set AGENTOPS_ALLOW_PRIVATE_ENDPOINTS=true "
            "to use local model servers."
        )
    return addresses[0]


class GuardedTransport(httpx.HTTPTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        port = request.url.port or (443 if request.url.scheme == "https" else 80)
        address = resolve_checked(host, port)
        request.extensions = {**request.extensions, "sni_hostname": host}
        request.url = request.url.copy_with(host=address)  # Host header was already set from the original URL
        return super().handle_request(request)


def validate_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise AppError(400, "bad_request", "The address must start with http:// or https://")
    if parts.username or parts.password:
        raise AppError(400, "bad_request", "Put credentials in the credential field, not in the address")
    return url.rstrip("/")


def guarded_client(timeout: float) -> httpx.Client:
    return httpx.Client(transport=GuardedTransport(retries=0), timeout=timeout, follow_redirects=False)
