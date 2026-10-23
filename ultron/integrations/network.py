"""Internet reachability probe."""

from __future__ import annotations

import socket

_PROBES: tuple[tuple[str, int], ...] = (("1.1.1.1", 443), ("8.8.8.8", 53))


def is_online(timeout: float = 2.0) -> bool:
    """True when a TCP connection to a well-known public resolver succeeds."""
    for host, port in _PROBES:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False
