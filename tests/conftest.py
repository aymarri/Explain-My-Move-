"""Shared helpers for the tests."""

import sys
from pathlib import Path

import chess
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from explain_my_move.engine import Engine, find_stockfish  # noqa: E402
from explain_my_move.explain import Line  # noqa: E402
from explain_my_move.scoring import Score  # noqa: E402
from explain_my_move.settings import data_folder  # noqa: E402


def make_line(board: chess.Board, moves: str = "", cp: int | None = None, mate: int | None = None):
    """An engine line written by hand, with the score from White's side."""
    view, parsed = board.copy(), []
    for san in moves.split():
        parsed.append(view.push_san(san))
    if cp is None and mate is None:
        cp = 0
    return Line(Score(cp=cp, mate=mate), tuple(parsed))


@pytest.fixture(scope="session")
def engine():
    """The real Stockfish. Tests that need it are skipped when it is missing."""
    path = find_stockfish(folder=data_folder() / "stockfish")
    if path is None:
        pytest.skip("Stockfish is not installed")
    engine = Engine(path)
    yield engine
    engine.close()
