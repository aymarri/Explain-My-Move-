"""Finds Stockfish, keeps it running and asks it about positions."""

from __future__ import annotations

import contextlib
import os
import queue
import shutil
import sys
import threading
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chess
import chess.engine

from .explain import Line
from .scoring import Score

# Positions searched per position analysed. Counting positions instead of
# seconds means a slow computer gives the same answer as a fast one.
DEPTHS = {"quick": 100_000, "standard": 400_000, "deep": 2_000_000}

# The copy of Stockfish that comes with the installed app.
BUNDLED = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "stockfish"

_ON_WINDOWS = os.name == "nt"
# Stockfish is a terminal program. Windows opens a terminal window for each one
# it starts from an app that has none, unless it is told not to. The second flag
# lets everything else on the computer go first, so a review does not slow it down.
_CREATE_NO_WINDOW = 0x08000000
_BELOW_NORMAL_PRIORITY = 0x00004000


class EngineMissing(RuntimeError):
    """Stockfish could not be found or would not start."""


def find_stockfish(chosen: str | None = None, folder: Path | None = None) -> str | None:
    """Looks for Stockfish and returns its path, or None.

    Order: the path the user chose, the STOCKFISH_PATH variable, the copy that came
    with the app, which is updated with it, the copy the app downloaded, then
    anything already on the computer.
    """
    for candidate in (chosen, os.environ.get("STOCKFISH_PATH")):
        if candidate and Path(candidate).is_file():
            return candidate
    folders = [BUNDLED, *([folder] if folder else [])]
    if not getattr(sys, "frozen", False):
        # Handy when working on the code. The installed app must not do this: it
        # can be started in any folder, and would run whatever lies there.
        folders.append(Path.cwd() / "stockfish")
    for place in folders:
        if place.is_dir():
            for path in sorted(place.rglob("stockfish*")):
                if path.is_file() and _looks_runnable(path):
                    return str(path)
    found = shutil.which("stockfish")
    if found:
        return found
    for usual in (
        "/usr/games/stockfish",
        "/opt/homebrew/bin/stockfish",
        "/usr/local/bin/stockfish",
    ):
        if Path(usual).is_file():
            return usual
    return None


def _looks_runnable(path: Path) -> bool:
    if os.name == "nt":
        return path.suffix.lower() == ".exe"
    return path.suffix in ("", ".bin") and os.access(path, os.X_OK)


class Engine:
    """One Stockfish process that stays open between questions.

    It runs on a single thread and forgets the previous position each time, so
    asking the same question always gives the same answer. Safe to share between
    threads: a lock lets one question through at a time.
    """

    def __init__(self, path: str, hash_mb: int = 32):
        self.path = path
        self.name = "Stockfish"
        self._hash_mb = hash_mb
        self._lock = threading.Lock()
        self._process: chess.engine.SimpleEngine | None = None

    def _start(self) -> chess.engine.SimpleEngine:
        if self._process is None:
            options = {}
            if _ON_WINDOWS:
                options["creationflags"] = _CREATE_NO_WINDOW | _BELOW_NORMAL_PRIORITY
            try:
                self._process = chess.engine.SimpleEngine.popen_uci(
                    self.path, timeout=20, **options
                )
                self._process.configure({"Threads": 1, "Hash": self._hash_mb})
            except (OSError, chess.engine.EngineError, TimeoutError) as error:
                self._process = None
                raise EngineMissing(f"Stockfish would not start: {error}") from error
            self.name = self._process.id.get("name", "Stockfish")
        return self._process

    def analyse(self, board: chess.Board, depth: str = "standard", lines: int = 3) -> list[Line]:
        """The best moves in a position, best first.

        A finished game gives one line with no moves, so callers never need a
        special case for checkmate or stalemate.
        """
        if not any(board.legal_moves):
            return [Line(Score.of_finished_game(board), ())]
        limit = chess.engine.Limit(nodes=DEPTHS[depth], time=60)
        with self._lock:
            for attempt in (1, 2):
                process = self._start()
                try:
                    # A new `game` object makes the engine clear its memory first.
                    infos = process.analyse(board, limit, multipv=lines, game=object())
                    break
                except (chess.engine.EngineTerminatedError, chess.engine.EngineError) as error:
                    self._discard()
                    if attempt == 2:
                        raise EngineMissing(f"Stockfish stopped working: {error}") from error
        found = [
            Line(Score.from_engine(info["score"]), tuple(info["pv"]))
            for info in infos
            if info.get("pv") and "score" in info
        ]
        if not found:
            raise EngineMissing("Stockfish gave no answer for this position.")
        return found

    def _discard(self) -> None:
        if self._process is not None:
            with contextlib.suppress(Exception):  # it may already be gone
                self._process.close()
            self._process = None

    def close(self) -> None:
        with self._lock:
            self._discard()


class EnginePool:
    """Several engines side by side, for searching many positions quickly."""

    def __init__(self, path: str, size: int | None = None):
        self.path = path
        self.size = size or max(1, min(8, (os.cpu_count() or 2) - 1))
        self._engines = [Engine(path) for _ in range(self.size)]
        self._free: queue.SimpleQueue[Engine] = queue.SimpleQueue()
        for engine in self._engines:
            self._free.put(engine)
        self._workers = ThreadPoolExecutor(self.size, thread_name_prefix="stockfish")

    @property
    def name(self) -> str:
        return self._engines[0].name

    def analyse(self, board: chess.Board, depth: str = "standard", lines: int = 3) -> list[Line]:
        engine = self._free.get()
        try:
            return engine.analyse(board, depth, lines)
        finally:
            self._free.put(engine)

    def analyse_all(
        self, boards: Iterable[chess.Board], depth: str = "standard"
    ) -> Iterator[list[Line]]:
        """Searches positions in parallel and yields the results in order."""
        waiting = [self._workers.submit(self.analyse, board, depth) for board in boards]
        try:
            for future in waiting:
                yield future.result()
        finally:
            for future in waiting:
                future.cancel()

    def rest(self) -> None:
        """Stops the engines to free their memory. The next question starts them again."""
        for engine in self._engines:
            engine.close()

    def close(self) -> None:
        self._workers.shutdown(wait=False, cancel_futures=True)
        for engine in self._engines:
            engine.close()
