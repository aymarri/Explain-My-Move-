"""One way to fetch something from the internet, used by imports and downloads."""

from __future__ import annotations

import contextlib
import ssl
import urllib.request
from functools import lru_cache

import certifi


@lru_cache(maxsize=1)
def _trusted() -> ssl.SSLContext:
    """The computer's own list of trusted certificates plus a standard one.

    The packaged app looks for the computer's list where the machine that built
    it kept its own, which on macOS and some Linux systems is the wrong place.
    """
    context = ssl.create_default_context()
    with contextlib.suppress(OSError):
        context.load_verify_locations(certifi.where())
    return context


def open_url(url: str, accept: str = "*/*", timeout: float = 30):
    """Opens a web address. Errors are the usual ones from `urllib`."""
    request = urllib.request.Request(
        url, headers={"Accept": accept, "User-Agent": "explain-my-move"}
    )
    return urllib.request.urlopen(request, timeout=timeout, context=_trusted())
