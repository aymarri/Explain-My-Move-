"""Recognises openings by position, so transpositions are named correctly."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import chess

_FILE = Path(__file__).parent / "data" / "openings.tsv"


@lru_cache(maxsize=1)
def _book() -> dict[str, tuple[str, str]]:
    book = {}
    with open(_FILE, encoding="utf-8") as file:
        for row in file:
            epd, eco, name = row.rstrip("\n").split("\t")
            book[epd] = (eco, name)
    return book


def in_book(board: chess.Board) -> bool:
    return board.epd() in _book()


def opening_name(board: chess.Board) -> tuple[str, str] | None:
    """The ECO code and name of this exact position, if it has one."""
    eco, name = _book().get(board.epd(), ("", ""))
    return (eco, name) if name else None
