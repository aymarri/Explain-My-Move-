"""Measures the tactic detectors against puzzles labelled by Lichess.

    python benchmarks/motifs.py
    python benchmarks/motifs.py --old path/to/version-1

The solver's moves in every puzzle are checked one by one, and the tactics we
report are compared with the labels Lichess gave the puzzle.

Precision: when we say "fork", how often is the puzzle labelled a fork?
Recall:    of the puzzles labelled a fork, how many did we spot?

`--old` measures the rules of the first version instead. Give it a folder with
that code, for example from `git worktree add ../version-1 ocr-a-level-nea`.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections.abc import Callable
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from explain_my_move.tactics import find_motifs  # noqa: E402

LABELS = {
    "fork": "Fork",
    "pin": "Pin",
    "skewer": "Skewer",
    "discoveredAttack": "Discovered attack",
    "doubleCheck": "Double check",
    "hangingPiece": "Free piece",
}
KINDS = {
    "fork": "fork",
    "pin": "pin",
    "exploits_pin": "pin",
    "skewer": "skewer",
    "discovered_attack": "discoveredAttack",
    "discovered_check": "discoveredAttack",
    "double_check": "doubleCheck",
}
# Lichess never gives these labels for the last move of a puzzle, because the
# solution stops before the tactic pays off. So the last move is not counted.
NOT_ON_LAST_MOVE = {"fork", "skewer", "discoveredAttack"}

Detector = Callable[[chess.Board, chess.Move, bool], set[str]]


def new_rules(board: chess.Board, move: chess.Move, first: bool) -> set[str]:
    found = set()
    for motif in find_motifs(board, move):
        if motif.kind in KINDS:
            found.add(KINDS[motif.kind])
        elif motif.kind == "wins_material" and first:
            free = motif.extra["undefended"] and not motif.extra["recapture"]
            if free and motif.extra["taken"] != chess.PAWN:
                found.add("hangingPiece")
    return found


def old_rules(folder: Path) -> Detector:
    sys.path.insert(0, str(folder))
    import explanation_engine as old

    checks = {
        "fork": old._creates_fork,
        "pin": old._creates_pin,
        "skewer": old._is_skewer,
        "discoveredAttack": old._is_discovered_attack,
    }

    def detect(board: chess.Board, move: chess.Move, first: bool) -> set[str]:
        found = {label for label, check in checks.items() if check(board.copy(), move)}
        if first and board.is_capture(move) and old._is_hanging(board.copy(), move.to_square):
            found.add("hangingPiece")
        return found

    return detect


def reported(fen: str, moves: list[str], detect: Detector) -> set[str]:
    """Every label we would give to one puzzle."""
    board = chess.Board(fen)
    board.push_uci(moves[0])
    solution = [chess.Move.from_uci(uci) for uci in moves[1:]]
    found = set()
    for i, move in enumerate(solution):
        if i % 2 == 0:
            labels = detect(board, move, i == 0)
            found |= labels - NOT_ON_LAST_MOVE if i == len(solution) - 1 else labels
        board.push(move)
    return found


def measure(path: Path, detect: Detector = new_rules) -> dict[str, dict]:
    counts = {label: {"hit": 0, "extra": 0, "missed": 0} for label in LABELS}
    with open(path, newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            truth = set(row["themes"].split())
            if "discoveredCheck" in truth:
                truth.add("discoveredAttack")
            said = reported(row["fen"], row["moves"].split(), detect)
            for label, count in counts.items():
                if label in said:
                    count["hit" if label in truth else "extra"] += 1
                elif label in truth:
                    count["missed"] += 1
    for count in counts.values():
        count["precision"] = count["hit"] / max(1, count["hit"] + count["extra"])
        count["recall"] = count["hit"] / max(1, count["hit"] + count["missed"])
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Measures the tactic detectors.")
    parser.add_argument(
        "puzzles", nargs="?", type=Path, default=ROOT / "tests" / "data" / "puzzles.csv"
    )
    parser.add_argument("--old", type=Path, help="folder with the first version's code")
    args = parser.parse_args()

    results = measure(args.puzzles, old_rules(args.old) if args.old else new_rules)
    print(f"{'Tactic':20}{'Precision':>10}{'Recall':>9}{'Reported':>10}{'Labelled':>10}")
    for label, count in results.items():
        print(
            f"{LABELS[label]:20}{count['precision']:>10.0%}{count['recall']:>9.0%}"
            f"{count['hit'] + count['extra']:>10}{count['hit'] + count['missed']:>10}"
        )


if __name__ == "__main__":
    main()
