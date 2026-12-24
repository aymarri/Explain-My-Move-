"""Where the app keeps its files, and the user's choices."""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

DEFAULTS = {
    "engine_path": "",
    "depth": "standard",
    "level": "beginner",
    "names": [],
    "theme": "system",
    "board": "green",
    "sound": "on",
    "updates": "on",
}
CHOICES = {
    "depth": ("quick", "standard", "deep"),
    "level": ("beginner", "intermediate"),
    "theme": ("system", "light", "dark"),
    "board": ("green", "blue", "brown", "grey"),
    "sound": ("on", "off"),
    "updates": ("on", "off"),
}


def data_folder() -> Path:
    """The usual place for app data on this system. Created when missing."""
    chosen = os.environ.get("EXPLAIN_MY_MOVE_HOME")
    if chosen:
        folder = Path(chosen)
    elif os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        folder = Path(base) / "ExplainMyMove"
    elif sys.platform == "darwin":
        folder = Path.home() / "Library" / "Application Support" / "ExplainMyMove"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
        folder = Path(base) / "explain-my-move"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


class Settings:
    """The user's choices, saved as a small JSON file."""

    def __init__(self, folder: Path):
        self._file = folder / "settings.json"
        self._lock = threading.Lock()
        self._values = dict(DEFAULTS)
        try:
            saved = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return  # first start, or a damaged file: use the defaults
        if isinstance(saved, dict):
            for key, value in saved.items():
                if _is_valid(key, value):
                    self._values[key] = value

    def __getitem__(self, key: str):
        return self._values[key]

    def to_dict(self) -> dict:
        return dict(self._values)

    def update(self, changes: dict) -> None:
        """Saves changes. Raises ValueError and saves nothing if any is invalid."""
        for key, value in changes.items():
            if not _is_valid(key, value):
                raise ValueError(f"Invalid value for {key!r}.")
        if "names" in changes:
            names = [name.strip() for name in changes["names"]]
            changes = {**changes, "names": list(dict.fromkeys(n for n in names if n))}
        with self._lock:
            self._values.update(changes)
            # Write to a second file first, so a crash cannot leave half a file.
            draft = self._file.with_suffix(".tmp")
            draft.write_text(json.dumps(self._values, indent=2), encoding="utf-8")
            draft.replace(self._file)

    def side_of(self, white: str, black: str) -> str | None:
        """Which side the user played, judged by their saved player names."""
        mine = {name.casefold() for name in self._values["names"]}
        sides = [
            side
            for side, name in (("white", white), ("black", black))
            if name.strip().casefold() in mine
        ]
        return sides[0] if len(sides) == 1 else None


def _is_valid(key: str, value) -> bool:
    if key not in DEFAULTS:
        return False
    if key in CHOICES:
        return value in CHOICES[key]
    if key == "names":
        return (
            isinstance(value, list)
            and len(value) <= 20
            and all(isinstance(name, str) and len(name) <= 80 for name in value)
        )
    return isinstance(value, str) and len(value) <= 1000
