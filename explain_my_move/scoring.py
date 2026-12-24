"""Scores, winning chances, move grades and accuracy.

Raw engine scores are a poor way to judge a move. Dropping from +9 to +7 loses
200 centipawns and changes nothing, while dropping from +1 to -1 loses the same
200 and can lose the game. So everything here is first turned into a winning
chance between 0 and 100, using the curve Lichess fitted to real games:

    win% = 100 / (1 + exp(-0.00368208 * centipawns))

A move is then graded by how much winning chance it gave away.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

import chess
import chess.engine

CP_LIMIT = 1000  # beyond ten pawns, extra advantage no longer means anything


@dataclass(frozen=True)
class Score:
    """An evaluation from White's point of view.

    Exactly one field is set. `mate` counts moves to mate, positive when White
    is the one mating. `winner` is used once checkmate is on the board.
    """

    cp: int | None = None
    mate: int | None = None
    winner: chess.Color | None = None

    @classmethod
    def from_engine(cls, score: chess.engine.PovScore) -> Score:
        white = score.white()
        if white.is_mate():
            return cls(mate=white.mate())
        return cls(cp=white.score())

    @classmethod
    def of_finished_game(cls, board: chess.Board) -> Score:
        """Score for a position with no legal moves."""
        if board.is_checkmate():
            return cls(winner=not board.turn)
        return cls(cp=0)

    @classmethod
    def from_dict(cls, saved: dict) -> Score:
        """The opposite of `to_dict`."""
        winner = saved["winner"]
        return cls(saved["cp"], saved["mate"], None if winner is None else winner == "white")

    def mate_for(self, color: chess.Color) -> int | None:
        """Moves until `color` gives mate, 0 if mate is on the board, else None."""
        if self.winner is not None:
            return 0 if self.winner == color else None
        if self.mate is None:
            return None
        moves = self.mate if color == chess.WHITE else -self.mate
        return moves if moves > 0 else None

    def pawns_for(self, color: chess.Color) -> float:
        """Centipawns from `color`'s side, with mates capped at the limit."""
        if self.cp is not None:
            value = max(-CP_LIMIT, min(CP_LIMIT, self.cp))
        else:
            value = CP_LIMIT if self.mate_for(chess.WHITE) is not None else -CP_LIMIT
        return value if color == chess.WHITE else -value

    def win_chance(self, color: chess.Color) -> float:
        """Winning chance for `color`, from 0 to 100."""
        if self.winner is not None:
            return 100.0 if self.winner == color else 0.0
        return win_chance(self.pawns_for(color))

    def text(self) -> str:
        """Short form for display, such as +0.45, #3 or 1-0."""
        if self.winner is not None:
            return "1-0" if self.winner == chess.WHITE else "0-1"
        if self.mate is not None:
            return f"#{self.mate}" if self.mate > 0 else f"#-{abs(self.mate)}"
        return f"{self.cp / 100:+.2f}"

    def describe(self) -> str:
        """The same score in plain words."""
        if self.winner is not None:
            return f"{color_name(self.winner)} has won by checkmate"
        if self.mate is not None:
            side = chess.WHITE if self.mate > 0 else chess.BLACK
            return f"{color_name(side)} has checkmate in {abs(self.mate)}"
        ahead = color_name(self.cp > 0)
        size = abs(self.cp)
        if size < 50:
            return "The position is about equal"
        if size < 150:
            return f"{ahead} is slightly better"
        if size < 350:
            return f"{ahead} is clearly better"
        return f"{ahead} is winning"

    def to_dict(self) -> dict:
        return {
            "cp": self.cp,
            "mate": self.mate,
            "winner": None if self.winner is None else color_name(self.winner).lower(),
            "text": self.text(),
            "words": self.describe(),
            "win": round(self.win_chance(chess.WHITE), 1),
        }


def color_name(color: chess.Color) -> str:
    return "White" if color else "Black"


def win_chance(centipawns: float) -> float:
    return 100 / (1 + math.exp(-0.00368208 * centipawns))


class Grade(StrEnum):
    """How good a move was. The value is the name shown to the user."""

    BRILLIANT = "Brilliant"
    GREAT = "Great"
    BEST = "Best"
    EXCELLENT = "Excellent"
    GOOD = "Good"
    TRICKY = "Tricky"
    THEORY = "Theory"
    FORCED = "Forced"
    INACCURACY = "Inaccuracy"
    MISTAKE = "Mistake"
    MISS = "Miss"
    BLUNDER = "Blunder"

    @property
    def is_bad(self) -> bool:
        return self in (Grade.INACCURACY, Grade.MISTAKE, Grade.MISS, Grade.BLUNDER)

    @property
    def is_serious(self) -> bool:
        return self in (Grade.MISTAKE, Grade.MISS, Grade.BLUNDER)

    @property
    def symbol(self) -> str:
        """The sign for score sheets, where a miss is written like any other mistake."""
        return _SYMBOLS.get(self, "")

    @property
    def nag(self) -> int | None:
        """The standard PGN annotation number, understood by other chess programs."""
        return _NAGS.get(self)


_SYMBOLS = {
    Grade.BRILLIANT: "!!",
    Grade.GREAT: "!",
    Grade.TRICKY: "!?",
    Grade.INACCURACY: "?!",
    Grade.MISTAKE: "?",
    Grade.MISS: "?",
    Grade.BLUNDER: "??",
}
_NAGS = {
    Grade.GREAT: 1,
    Grade.MISTAKE: 2,
    Grade.MISS: 2,
    Grade.BRILLIANT: 3,
    Grade.BLUNDER: 4,
    Grade.TRICKY: 5,
    Grade.INACCURACY: 6,
}

# Winning chance lost, in percentage points. These are the limits Chess.com gives
# for its marks (0.02, 0.05, 0.10 and 0.20 expected points).
EXCELLENT_LOSS = 2.0
INACCURACY_LOSS = 5.0
MISTAKE_LOSS = 10.0
BLUNDER_LOSS = 20.0
# Winning chance from which a position counts as a chance to win, about a pawn ahead.
PROMISING = 60.0


def grade_by_loss(before: Score, after: Score, mover: chess.Color) -> Grade:
    """Grades a move from the best score available and the score it led to."""
    had_mate = before.mate_for(mover)
    has_mate = after.mate_for(mover)
    gets_mated = after.mate_for(not mover)
    was_getting_mated = before.mate_for(not mover)
    after_cp = after.pawns_for(mover)
    before_cp = before.pawns_for(mover)

    if has_mate is not None:
        return Grade.BEST if had_mate is None or has_mate <= had_mate else Grade.EXCELLENT
    if had_mate is not None:
        # A forced mate slipped away. Still being completely winning softens it.
        if gets_mated is None and after_cp >= 999:
            return Grade.INACCURACY
        if gets_mated is None and after_cp >= 700:
            return Grade.MISTAKE
        return Grade.BLUNDER
    if gets_mated is not None and was_getting_mated is None:
        # Walked into a forced mate. It matters less if the game was already lost.
        if before_cp <= -999:
            return Grade.INACCURACY
        if before_cp <= -700:
            return Grade.MISTAKE
        return Grade.BLUNDER

    loss = win_loss(before, after, mover)
    if loss >= BLUNDER_LOSS:
        return Grade.BLUNDER
    if loss >= MISTAKE_LOSS:
        return Grade.MISTAKE
    if loss >= INACCURACY_LOSS:
        return Grade.INACCURACY
    if loss >= EXCELLENT_LOSS:
        return Grade.GOOD
    return Grade.EXCELLENT


def is_miss(
    grade: Grade, before: Score, after: Score, mover: chess.Color, earlier: Score | None = None
) -> bool:
    """Whether a weak move wasted a chance and did no other harm.

    `earlier` is the score before the opponent's last move. If that move was a
    mistake that gave the mover an advantage, a miss hands it back: the mover is
    about where they were before. Letting a forced mate go is a miss too, as long as
    the mover is still winning.
    """
    if not grade.is_serious or after.mate_for(not mover) is not None:
        return False
    now = after.win_chance(mover)
    if before.mate_for(mover) is not None and win_loss(before, after, mover) < BLUNDER_LOSS:
        return True
    if earlier is None:
        return False
    then, chance = earlier.win_chance(mover), before.win_chance(mover)
    offered = chance >= PROMISING and chance - then >= MISTAKE_LOSS
    return offered and now >= then - INACCURACY_LOSS


def win_loss(before: Score, after: Score, mover: chess.Color) -> float:
    """Winning chance given away by a move. Never negative."""
    return max(0.0, before.win_chance(mover) - after.win_chance(mover))


# How accuracy is worked out. Chess.com does not publish its formula, so these four
# numbers were fitted to the accuracy it gave in real games. benchmarks/accuracy.py
# measures how close they come, and fits them again with --fit.
ACCURACY_CURVE = 0.00296
ACCURACY_DROP = 0.0381
ACCURACY_BEND = 1.487
ACCURACY_MEAN = 0.367


def move_accuracy(before: Score, after: Score, mover: chess.Color) -> float:
    """Accuracy of one move from 0 to 100, for a move that was not the best one."""
    loss = _expected(before, mover) - _expected(after, mover)
    return 100 * math.exp(-ACCURACY_DROP * max(0.0, loss) ** ACCURACY_BEND)


def _expected(score: Score, color: chess.Color) -> float:
    """Winning chance for accuracy only.

    It rises more slowly than the usual one and has no limit at ten pawns, so
    throwing away a forced mate in a won game still costs a little.
    """
    if score.cp is None:
        return 100.0 if score.mate_for(color) is not None else 0.0
    return 100 / (1 + math.exp(-ACCURACY_CURVE * (score.cp if color else -score.cp)))


def mean_accuracy(moves: Iterable[float]) -> float | None:
    """Accuracy over several moves.

    A plain average hides three blunders behind forty easy moves. This one, a power
    mean, leans towards the weakest moves without letting a single one decide.
    """
    values = [max(1.0, value) ** ACCURACY_MEAN for value in moves]
    if not values:
        return None
    return round((sum(values) / len(values)) ** (1 / ACCURACY_MEAN), 1)
