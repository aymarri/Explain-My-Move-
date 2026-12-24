"""Rebuilds explain_my_move/data/openings.tsv from the Lichess opening list.

    python tools/build_openings.py

The source is https://github.com/lichess-org/chess-openings, which is in the
public domain (CC0). Every position on the way to a named opening is stored, so
the app can tell when a game leaves known theory.
"""

from __future__ import annotations

import csv
import io
import urllib.request
from pathlib import Path

import chess
import chess.pgn

SOURCE = "https://raw.githubusercontent.com/lichess-org/chess-openings/master/{}.tsv"
TARGET = Path(__file__).resolve().parent.parent / "explain_my_move" / "data" / "openings.tsv"


def main() -> None:
    named: dict[str, tuple[str, str]] = {}
    known: dict[str, None] = {}
    for volume in "abcde":
        with urllib.request.urlopen(SOURCE.format(volume), timeout=30) as response:
            text = response.read().decode("utf-8")
        for row in csv.DictReader(io.StringIO(text), delimiter="\t"):
            board = chess.pgn.read_game(io.StringIO(row["pgn"])).end().board()
            named[board.epd()] = (row["eco"], row["name"])
            while board.move_stack:
                known.setdefault(board.epd())
                board.pop()
    with open(TARGET, "w", encoding="utf-8", newline="\n") as file:
        for epd in sorted(known):
            eco, name = named.get(epd, ("", ""))
            file.write(f"{epd}\t{eco}\t{name}\n")
    print(f"{len(known)} positions, {len(named)} named openings -> {TARGET}")


if __name__ == "__main__":
    main()
