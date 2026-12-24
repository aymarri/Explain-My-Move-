"""Looks for a newer version. Only asks GitHub for the latest release and sends nothing."""

from __future__ import annotations

import json
from collections.abc import Callable

from . import __version__
from .internet import open_url

LATEST = "https://api.github.com/repos/aymarri/Explain-My-Move-/releases/latest"
PAGE = "https://github.com/aymarri/Explain-My-Move-/releases/latest"


def _ask() -> dict:
    with open_url(LATEST, "application/vnd.github+json", timeout=10) as reply:
        return json.load(reply)


def newer_version(ask: Callable[[], dict] = _ask, current: str = __version__) -> str | None:
    """The number of a newer release, or None if this is the newest.

    Raises OSError or ValueError when GitHub cannot be reached or understood.
    """
    release = ask()
    if not isinstance(release, dict):
        raise ValueError("unexpected answer")
    latest = str(release.get("tag_name", "")).removeprefix("v")
    return latest if _parts(latest) > _parts(current) else None


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))
