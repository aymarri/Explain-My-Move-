"""Keeps one copy of the app running and lets later starts talk to it.

The first copy holds a lock on a file in the data folder and writes down where it
can be reached. The system releases the lock if the app crashes, so it can never
be left behind.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path

if os.name == "nt":
    import msvcrt

    def _lock(file) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)

else:
    import fcntl

    def _lock(file) -> None:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


class Instance:
    def __init__(self, folder: Path):
        self._lock_file = folder / "app.lock"
        self._address_file = folder / "app.address"
        self._held = None

    def claim(self) -> bool:
        """True if this is the only copy. False if another one is running."""
        file = open(self._lock_file, "a+b")  # noqa: SIM115 (kept open while the app runs)
        try:
            _lock(file)
        except OSError:
            file.close()
            return False
        self._held = file
        self._address_file.unlink(missing_ok=True)
        return True

    def announce(self, url: str) -> None:
        self._address_file.write_text(url, encoding="utf-8")

    def other(self, patience: float = 20) -> str | None:
        """The address of the running copy. It may still be starting, so this waits."""
        end = time.monotonic() + patience
        while True:
            try:
                url = self._address_file.read_text(encoding="utf-8")
                if url.startswith("http://127.0.0.1:") and is_our_app(url):
                    return url
            except OSError:
                pass
            if time.monotonic() > end:
                return None
            time.sleep(0.2)

    def release(self) -> None:
        if self._held is not None:
            self._address_file.unlink(missing_ok=True)
            self._held.close()
            self._held = None


def is_our_app(url: str) -> bool:
    try:
        with _direct.open(url + "api/state", timeout=2) as reply:
            return json.load(reply).get("app") == "explain-my-move"
    except (OSError, ValueError):
        return False


def tell(url: str, pgn: str) -> bool:
    """Hands a game to the running copy and asks it to come to the front."""
    request = urllib.request.Request(
        url + "api/open",
        json.dumps({"pgn": pgn}).encode(),
        {"Content-Type": "application/json"},
    )
    try:
        with _direct.open(request, timeout=10) as reply:
            return bool(json.load(reply).get("shown"))
    except (OSError, ValueError):
        return False


# The app is on this computer, so a proxy meant for the internet must not be used.
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
