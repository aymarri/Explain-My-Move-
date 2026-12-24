"""Compares our accuracy with the one Chess.com gave in real games.

    python benchmarks/accuracy.py
    python benchmarks/accuracy.py --fit

`tests/data/accuracy.jsonl` holds games that players had reviewed on Chess.com, from
beginners to masters. Each line has the accuracy Chess.com showed for White and
Black, the score of every position by our Stockfish at the normal setting, and
which moves were Stockfish's own choice. There are no names and no moves in it.

`--fit` finds the four numbers in scoring.py again. It needs SciPy, and only looks at
the games marked for fitting. The others were kept apart to measure with, because a
formula always looks good on the games it was made from.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from explain_my_move import scoring  # noqa: E402
from explain_my_move.scoring import Score, mean_accuracy, move_accuracy  # noqa: E402

DATA = ROOT / "tests" / "data" / "accuracy.jsonl"
NUMBERS = ("ACCURACY_CURVE", "ACCURACY_DROP", "ACCURACY_BEND", "ACCURACY_MEAN")


def read_score(text: str) -> Score:
    if text in ("1-0", "0-1"):
        return Score(winner=text == "1-0")
    return Score(mate=int(text[1:])) if text.startswith("#") else Score(cp=int(text))


def load(fit: bool) -> list[dict]:
    games = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines()]
    games = [game for game in games if game["fit"] == fit]
    for game in games:
        game["scores"] = [read_score(text) for text in game["scores"]]
    return games


def differences(games: list[dict]) -> list[float]:
    """Our accuracy minus theirs, for every player."""
    result = []
    for game in games:
        ours = {chess.WHITE: [], chess.BLACK: []}
        for i, best in enumerate(game["best"]):
            mover = i % 2 == 0
            before, after = game["scores"][i], game["scores"][i + 1]
            ours[mover].append(100.0 if best == "1" else move_accuracy(before, after, mover))
        result += [mean_accuracy(ours[c]) - game["theirs"][not c] for c in ours]
    return result


def average_error(games: list[dict]) -> float:
    found = differences(games)
    return sum(abs(d) for d in found) / len(found)


def fit(games: list[dict]) -> None:
    from scipy.optimize import minimize

    start = [getattr(scoring, name) for name in NUMBERS]

    def error(scale) -> float:
        for name, value, factor in zip(NUMBERS, start, scale):
            setattr(scoring, name, value * abs(factor))
        return average_error(games)

    found = minimize(error, [1.0] * 4, method="Nelder-Mead", options={"maxfev": 250})
    for name, value, factor in zip(NUMBERS, start, found.x):
        setattr(scoring, name, value * abs(factor))
        print(f"{name} = {value * abs(factor):.4g}")
    print(f"average error on these {len(games)} games: {found.fun:.2f}")


if __name__ == "__main__":
    if "--fit" in sys.argv:
        fit(load(True))
    games = load(False)
    found = differences(games)
    sizes = sorted(abs(d) for d in found)
    print(f"{len(games)} games that were not used for fitting, {len(found)} players")
    print(
        f"average error {sum(sizes) / len(sizes):.1f} points, half are within {sizes[len(sizes) // 2]:.1f}"
    )
    print(f"we are {sum(found) / len(found):+.1f} points higher on average")
    for limit in (5, 10):
        print(f"{sum(s <= limit for s in sizes) / len(sizes):.0%} within {limit} points")
