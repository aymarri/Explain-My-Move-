"""Scores, winning chances, move grades and accuracy.

Raw engine scores are a poor way to judge a move. Dropping from +9 to +7 loses
200 centipawns and changes nothing, while dropping from +1 to -1 loses the same
200 and can lose the game. So everything here is first turned into a winning
chance between 0 and 100, using the curve Lichess fitted to real games:

    win% = 50 + 50 * (2 / (1 + exp(-0.00368208 * centipawns)) - 1)

A move is then graded by how much winning chance it gave away.
"""

from __future__ import annotations

import math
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
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * centipawns)) - 1)


class Grade(StrEnum):
    """How good a move was. The value is the name shown to the user."""

    BRILLIANT = "Brilliant"
    GREAT = "Great"
    BEST = "Best"
    EXCELLENT = "Excellent"
    GOOD = "Good"
    BOOK = "Book"
    FORCED = "Forced"
    INACCURACY = "Inaccuracy"
    MISTAKE = "Mistake"
    BLUNDER = "Blunder"

    @property
    def is_bad(self) -> bool:
        return self in (Grade.INACCURACY, Grade.MISTAKE, Grade.BLUNDER)

    @property
    def symbol(self) -> str:
        return _SYMBOLS.get(self, "")

    @property
    def nag(self) -> int | None:
        """The standard PGN annotation number, understood by other chess programs."""
        return _NAGS.get(self)


_SYMBOLS = {
    Grade.BRILLIANT: "!!",
    Grade.GREAT: "!",
    Grade.INACCURACY: "?!",
    Grade.MISTAKE: "?",
    Grade.BLUNDER: "??",
}
_NAGS = {
    Grade.GREAT: 1,
    Grade.MISTAKE: 2,
    Grade.BRILLIANT: 3,
    Grade.BLUNDER: 4,
    Grade.INACCURACY: 6,
}

# Winning chance lost, in percentage points. The first three limits are the ones
# in the Lichess source code (0.1, 0.2 and 0.3 on its scale from -1 to 1).
INACCURACY_LOSS = 5.0
MISTAKE_LOSS = 10.0
BLUNDER_LOSS = 15.0
EXCELLENT_LOSS = 2.0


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


def win_loss(before: Score, after: Score, mover: chess.Color) -> float:
    """Winning chance given away by a move. Never negative."""
    return max(0.0, before.win_chance(mover) - after.win_chance(mover))


def move_accuracy(loss: float) -> float:
    """Accuracy of one move from 0 to 100, on the Lichess curve."""
    if loss <= 0:
        return 100.0
    value = 103.1668100711649 * math.exp(-0.04354415386753951 * loss) - 3.166924740191411
    return max(0.0, min(100.0, value + 1))


def game_accuracy(
    win_chances: list[float],
    first_to_move: chess.Color = chess.WHITE,
    losses: list[float] | None = None,
    only: set[int] | None = None,
) -> dict:
    """Accuracy of each side over a whole game, computed the way Lichess does.

    `win_chances` holds White's winning chance in every position, starting with
    the one before the first move. Moves played in sharp, swinging positions
    count for more, and the harmonic mean stops a few blunders from hiding
    behind a long run of easy moves.

    `losses` can give what each move cost. Without it the cost is the drop in
    winning chance, which also counts the times the engine changed its mind.

    `only` limits the result to some of the moves (by index), such as one phase.
    """
    result = {chess.WHITE: None, chess.BLACK: None}
    moves = len(win_chances) - 1
    if moves < 1:
        return result

    window = max(2, min(8, moves // 10))
    window = min(window, len(win_chances))
    windows = [win_chances[:window]] * (window - 2)
    windows += [win_chances[i : i + window] for i in range(len(win_chances) - window + 1)]

    per_side: dict[chess.Color, list[tuple[float, float]]] = {chess.WHITE: [], chess.BLACK: []}
    for i in range(moves):
        if only is not None and i not in only:
            continue
        mover = first_to_move if i % 2 == 0 else not first_to_move
        drop = win_chances[i] - win_chances[i + 1]
        loss = losses[i] if losses else (drop if mover == chess.WHITE else -drop)
        accuracy = move_accuracy(loss)
        weight = max(0.5, min(12.0, _deviation(windows[min(i, len(windows) - 1)])))
        per_side[mover].append((accuracy, weight))

    for color, entries in per_side.items():
        if entries:
            weighted = sum(a * w for a, w in entries) / sum(w for _, w in entries)
            harmonic = len(entries) / sum(1 / max(a, 0.01) for a, _ in entries)
            result[color] = round((weighted + harmonic) / 2, 1)
    return result


def _deviation(values: list[float]) -> float:
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
