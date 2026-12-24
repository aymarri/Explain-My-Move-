"""Groups the reasons behind weak moves into habits a player can work on."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Habit:
    key: str
    name: str
    tip: str
    kinds: frozenset[str]


HABITS = (
    Habit(
        "loose_pieces",
        "Leaving pieces in danger",
        "Before you let go of a piece, look at every capture your opponent will have. Ask what "
        "the piece you are moving was protecting.",
        frozenset(
            {
                "hangs_piece",
                "bad_capture",
                "loses_exchange",
                "loses_material",
                "ignores_threat",
                "abandons_piece",
                "opens_line",
            }
        ),
    ),
    Habit(
        "their_tactics",
        "Missing the opponent's tactics",
        "After choosing a move, find your opponent's most annoying reply: checks first, then "
        "captures, then attacks on two things at once.",
        frozenset({"gets_trapped"}),
    ),
    Habit(
        "own_chances",
        "Missing your own chances",
        "When your opponent has just moved, ask what that move left undefended. Look at checks, "
        "captures and threats before quieter moves.",
        frozenset({"underpromotes"}),
    ),
    Habit(
        "checkmates",
        "Checkmates",
        "Whenever a king has few squares left, look at every check, for both sides, before "
        "anything else.",
        frozenset({"allows_mate", "misses_mate"}),
    ),
    Habit(
        "king_safety",
        "King safety",
        "Castle early, keep the pawns in front of your king where they are, and think twice "
        "before allowing a check that stops you castling.",
        frozenset({"king_stuck", "king_exposed", "loses_castling", "loosens_king"}),
    ),
    Habit(
        "development",
        "Slow development",
        "In the opening, move each knight and bishop once, castle, and leave the queen at home "
        "until the smaller pieces are out.",
        frozenset({"undevelops", "early_queen", "moves_twice"}),
    ),
    Habit(
        "pawns",
        "Pawn structure",
        "Pawns cannot move backwards. Before a capture or a push, check whether it leaves "
        "doubled pawns or lets an enemy pawn run.",
        frozenset({"pawns_broken", "doubles_pawns", "passed_pawn_runs"}),
    ),
    Habit(
        "quiet_play",
        "Choosing a plan",
        "When nothing is under attack, find your least useful piece and give it a better square.",
        frozenset({"misses_idea", "helps_opponent", "passive", "slow"}),
    ),
)
_BY_KEY = {habit.key: habit for habit in HABITS}
_BY_KIND = {kind: habit for habit in HABITS for kind in habit.kinds}


def habit_of(kind: str | None) -> Habit:
    """The habit behind one kind of problem."""
    if kind in _BY_KIND:
        return _BY_KIND[kind]
    if kind and kind.startswith("misses_"):
        return _BY_KEY["own_chances"]
    if kind and kind.startswith("allows_"):
        return _BY_KEY["their_tactics"]
    return _BY_KEY["quiet_play"]
