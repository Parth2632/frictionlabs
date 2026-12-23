"""Decide whether a user-supplied URL is safe for our browser to visit."""

import ipaddress
import socket
from urllib.parse import urlsplit


def check_target_url(url: str, allow_private: bool) -> str | None:
    """Return an error message, or None if the URL is fine."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "Only http:// and https:// URLs are supported."
    if allow_private:
        return None
    # A public deployment must not let a user aim the browser at its own network
    # (cloud metadata endpoints, the database, other containers...).
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, None)}
    except socket.gaierror:
        return "That hostname does not resolve."
    for address in addresses:
        if not ipaddress.ip_address(address).is_global:
            return "That address is not on the public internet, so it cannot be tested."
    return None
