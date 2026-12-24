"""The building block of every explanation: one true statement about a move."""

from __future__ import annotations

from dataclasses import dataclass

import chess

GOOD, BAD, INFO = "good", "bad", "info"
BEGINNER, INTERMEDIATE = "beginner", "intermediate"


@dataclass(frozen=True)
class Point:
    """One statement, worded for both levels, with the squares that prove it.

    `kind` is a stable name used for statistics and tests, `label` is a few
    words for the move list, and `weight` decides what is worth saying first.
    """

    kind: str
    label: str
    beginner: str
    intermediate: str
    weight: int
    tone: str = GOOD
    squares: tuple[chess.Square, ...] = ()
    arrows: tuple[tuple[chess.Square, chess.Square], ...] = ()

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "label": self.label,
            "tone": self.tone,
            "text": {BEGINNER: self.beginner, INTERMEDIATE: self.intermediate},
            "squares": [chess.square_name(s) for s in self.squares],
            "arrows": [[chess.square_name(a), chess.square_name(b)] for a, b in self.arrows],
        }


def piece_at(board: chess.Board, square: chess.Square) -> str:
    """For example "knight on d5"."""
    return f"{piece_name(board, square)} on {chess.square_name(square)}"


def piece_name(board: chess.Board, square: chess.Square) -> str:
    return chess.piece_name(board.piece_type_at(square))


def join_words(words: list[str]) -> str:
    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def material_words(pawns: int) -> str:
    """Describes an amount of material the way a player would say it."""
    return {
        1: "a pawn",
        2: "two pawns' worth of material",
        3: "a piece",
        4: "a piece and a pawn",
        5: "a rook",
        6: "two pieces",
        8: "a queen for a pawn",
        9: "a queen",
    }.get(pawns, f"about {pawns} pawns' worth of material")


def side(color: chess.Color) -> str:
    return "White" if color else "Black"
