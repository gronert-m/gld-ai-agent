"""Test-only network guard, injected into every pipeline subprocess via PYTHONPATH.

Step 5 fetches ILOSTAT and WDI benchmarks and downloads the ISIC/ISCO universe lists,
and ``validate_mapping.py`` fetches the live GLD template when ``--template-file`` is
absent. Every one of those runs in a subprocess, so an in-process mock cannot reach them.
CPython imports ``sitecustomize`` at interpreter start-up for any interpreter whose
``sys.path`` contains this folder, which is the one hook that does.

A blocked call raises, the production code catches it exactly as it catches a real
outage, and the check is recorded ``not_accessible``. The tests are therefore hermetic
and identical on a networked and an offline machine: a fixture, not the internet,
decides what a test asserts.
"""

from __future__ import annotations

import socket


class NetworkBlockedInTests(OSError):
    """Raised in place of any outbound connection made from a test."""


def _blocked(*args: object, **kwargs: object) -> None:
    raise NetworkBlockedInTests(
        "The GLD pipeline test suite blocks network access. A test reached for an "
        "external service instead of a fixture."
    )


socket.socket.connect = _blocked  # type: ignore[method-assign]
socket.socket.connect_ex = _blocked  # type: ignore[method-assign]
socket.create_connection = _blocked  # type: ignore[assignment]
socket.getaddrinfo = _blocked  # type: ignore[assignment]
