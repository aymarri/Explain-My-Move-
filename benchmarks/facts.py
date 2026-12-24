"""Checks that explanations only mention things that are really on the board.

    python benchmarks/facts.py

Every Lichess puzzle starts with a real blunder and then shows how it was
punished. This explains both, and then checks each sentence:

* "knight on d5" needs a knight on d5 in the position before the move, after
  it, or in one of the lines being discussed;
* a move such as Nxe5 has to be legal in one of those positions, or be a real
  threat if the other side could move twice.

Published tests found that GPT-4o breaks these rules in 46% of its comments on
chess moves (https://arxiv.org/abs/2410.20811).
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from explain_my_move.explain import Line, explain  # noqa: E402
from explain_my_move.scoring import Grade, Score  # noqa: E402

PLACED = re.compile(r"\b(pawn|knight|bishop|rook|queen|king) on ([a-h][1-8])\b")
MOVE = re.compile(
    r"(?<![\w.])(O-O(?:-O)?|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|(?:[a-h]x)?[a-h][1-8]=[QRBN]|[a-h]x[a-h][1-8])"
    r"(?![\w=])"
)


def positions(start: chess.Board, moves) -> list[chess.Board]:
    """The position before a line and after each of its moves."""
    result, view = [start.copy()], start.copy()
    for move in moves:
        if not view.is_legal(move):
            break
        view.push(move)
        result.append(view.copy())
    return result


def wrong_claims(text: str, boards: list[chess.Board]) -> list[str]:
    """Everything a sentence mentions that is not true in any of the positions."""
    wrong = []
    for name, square in PLACED.findall(text):
        wanted = chess.PIECE_NAMES.index(name)
        if not any(b.piece_type_at(chess.parse_square(square)) == wanted for b in boards):
            wrong.append(f"{name} on {square}")
    for san in MOVE.findall(text):
        if not any(_possible(board, san) for board in boards):
            wrong.append(san)
    return wrong


def _possible(board: chess.Board, san: str) -> bool:
    views = [board]
    if not board.is_check():
        threat = board.copy()
        threat.push(chess.Move.null())
        views.append(threat)
    for view in views:
        try:
            view.parse_san(san)
            return True
        except ValueError:
            continue
    return False


def cases(row: dict):
    """The blunder that starts a puzzle, and the first move of its solution."""
    before = chess.Board(row["fen"])
    blunder, *solution = (chess.Move.from_uci(uci) for uci in row["moves"].split())
    solver = not before.turn
    winning = Score(cp=600 if solver else -600)
    level = Score(cp=0)
    # Any other legal move stands in for what should have been played.
    other = next((m for m in before.legal_moves if m != blunder), blunder)
    punished = Line(winning, tuple(solution))
    yield before, blunder, Grade.BLUNDER, Line(level, (other,)), punished
    after = before.copy()
    after.push(blunder)
    yield after, solution[0], Grade.BEST, punished, Line(winning, tuple(solution[1:]))


def check(rows: list[dict]) -> tuple[int, list[tuple[str, str, list[str]]]]:
    """Counts the sentences written and collects every false one."""
    sentences, false = 0, []
    for row in rows:
        for before, move, grade, best, played in cases(row):
            said = explain(before, move, grade, best, played)
            boards = positions(before, best.moves) + positions(before, (move, *played.moves))
            for point in (*said.points, *said.better_points):
                for text in (point.beginner, point.intermediate):
                    sentences += 1
                    wrong = wrong_claims(text, boards)
                    if wrong:
                        false.append((row["id"], text, wrong))
    return sentences, false


def read(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def main() -> None:
    parser = argparse.ArgumentParser(description="Checks explanations against the board.")
    parser.add_argument(
        "puzzles", nargs="?", type=Path, default=ROOT / "tests" / "data" / "puzzles.csv"
    )
    args = parser.parse_args()
    rows = read(args.puzzles)
    with ProcessPoolExecutor() as workers:
        parts = list(workers.map(check, [rows[i::32] for i in range(32)]))
    sentences = sum(count for count, _ in parts)
    false = [claim for _, claims in parts for claim in claims]
    for puzzle, text, wrong in false[:20]:
        print(f"{puzzle}: {', '.join(wrong)} in: {text}")
    print(f"{sentences} sentences, {len(false)} mention something that is not on the board")


if __name__ == "__main__":
    main()
