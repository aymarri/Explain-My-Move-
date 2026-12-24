"""Checks our grades against the ones Lichess gave in annotated games.

    python benchmarks/grades.py games.pgn

The file needs games with [%eval ...] comments, as found in the exports on
https://database.lichess.org. We grade every move from the evaluations in the
file and compare with the ?!, ? and ?? marks Lichess put there.

Lichess calls a move a blunder from 15 points of winning chances and we do from 20,
so some of its ?? are a ? here. Use games from recent years: Lichess marked older ones
by other rules.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from explain_my_move.scoring import Score, grade_by_loss

MOVE = re.compile(r"[a-hNBRQKO][^\s{}?!]*?([?!]{0,2}) \{ [^}]*?\[%eval (#?-?[\d.]+)\]")


def read_eval(text: str) -> Score:
    if text.startswith("#"):
        return Score(mate=int(text[1:]))
    return Score(cp=round(float(text) * 100))


def measure(path: Path) -> Counter:
    counts = Counter()
    for game in re.split(r"\n\n(?=\[Event )", path.read_text(encoding="utf-8")):
        if "[FEN " in game:
            continue
        before, mover = Score(cp=15), chess.WHITE
        for mark, value in MOVE.findall(game.split("\n\n")[-1]):
            after = read_eval(value)
            counts[grade_by_loss(before, after, mover).symbol, mark if mark != "!" else ""] += 1
            before, mover = after, not mover
    return counts


if __name__ == "__main__":
    counts = measure(Path(sys.argv[1]))
    total = sum(counts.values())
    same = sum(n for (ours, theirs), n in counts.items() if ours == theirs)
    flagged = sum(n for (ours, theirs), n in counts.items() if bool(ours) == bool(theirs))
    print(f"{total} moves")
    print(f"{flagged / total:.2%} agreement on whether the move was an error at all")
    print(f"{same / total:.2%} agreement on the exact mark")
    for (ours, theirs), n in counts.most_common():
        if ours != theirs:
            print(f"  we said {ours or 'fine':5} Lichess said {theirs or 'fine':5} {n}")
