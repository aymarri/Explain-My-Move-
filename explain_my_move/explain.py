"""Explains why a move is good or bad.

The engine says how good a move is. This module works out the reason, using
three sources that can all be checked on the board:

1. the move itself: what it captures, attacks, defends or prepares;
2. the engine's best reply: how a weak move gets punished;
3. the engine's best move: what should have been played, and why.

Nothing is guessed. If a cause cannot be confirmed, the explanation says so
plainly instead of inventing one.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import chess

from . import strategy
from .exchange import (
    VALUE,
    captured_piece,
    exchange_value,
    forced_gain,
    mates_in_one,
    settled_material,
    winnable,
    worth,
)
from .points import (
    BAD,
    INFO,
    Point,
    join_words,
    material_words,
    piece_at,
    piece_name,
    side,
)
from .scoring import Grade, Score
from .tactics import Motif, find_motifs

MAX_POINTS = 3


@dataclass(frozen=True)
class Line:
    """One engine line: the moves it expects and the score they lead to."""

    score: Score
    moves: tuple[chess.Move, ...]


@dataclass
class Explanation:
    """Everything said about one move."""

    points: list[Point] = field(default_factory=list)
    better_move: str | None = None
    better_points: list[Point] = field(default_factory=list)
    better_line: list[str] = field(default_factory=list)
    reply_line: list[str] = field(default_factory=list)

    @property
    def theme(self) -> str | None:
        return self.points[0].kind if self.points else None

    def to_dict(self) -> dict:
        return {
            "points": [p.to_dict() for p in self.points],
            "better_move": self.better_move,
            "better_points": [p.to_dict() for p in self.better_points],
            "better_line": self.better_line,
            "reply_line": self.reply_line,
        }


def explain(
    before: chess.Board,
    move: chess.Move,
    grade: Grade,
    best: Line,
    played: Line,
) -> Explanation:
    """Explains `move`.

    `best` is the engine's line from the position before the move. `played` is
    the line after it, so its first move is the opponent's reply.
    """
    result = Explanation(reply_line=san_line(before, (move, *played.moves))[1:])
    best_move = best.moves[0] if best.moves else None

    if not grade.is_bad:
        points = merits(before, move, played, grade)
        if grade is Grade.TRICKY:
            points.insert(0, _tricky(before, move, played.moves[0]))
        result.points = points[:MAX_POINTS]
        if best_move and best_move != move and grade in (Grade.GOOD, Grade.TRICKY):
            result.better_move = before.san(best_move)
            result.better_line = san_line(before, best.moves)
            result.better_points = merits(before, best_move, _after_first(best))[:1]
        return result

    result.points = problems(before, move, best, played)[:MAX_POINTS]
    if best_move and best_move != move:
        result.better_move = before.san(best_move)
        result.better_line = san_line(before, best.moves)
        result.better_points = _why_better(before, move, best, played, result.points)
    return result


# Reasons that name no concrete damage, so there is nothing for a better move to prevent.
_VAGUE = {"misses_idea", "helps_opponent", "passive", "slow"}


def _why_better(
    before: chess.Board, move: chess.Move, best: Line, played: Line, wrong: list[Point]
) -> list[Point]:
    """Reasons for the best move, without repeating what was said about the played one."""
    best_move = best.moves[0]
    said = " ".join(p.beginner for p in wrong)
    reasons = merits(before, best_move, _after_first(best))
    reasons = [r for r in reasons if r.beginner not in said]
    # Something both moves do is not what makes one better, so it comes last.
    shared = {p.kind for p in merits(before, move, played)}
    reasons = sorted(reasons, key=lambda r: r.kind in shared)[:2]
    if not reasons or reasons[0].kind != "quiet":
        return reasons
    # A quiet move is often best because of what it prevents.
    if not played.moves or not wrong or wrong[0].kind in _VAGUE:
        return reasons
    reply = played.moves[0]
    if wrong[0].arrows[:1] != ((reply.from_square, reply.to_square),):
        return reasons  # the opponent's reply was not the problem
    if reply.to_square == move.to_square:
        return reasons  # it took the piece that moved, so it means nothing after another move
    after = _push(before, best_move)
    if not after.is_legal(reply):
        return reasons
    name = after.san(reply)
    return [
        Point(
            "prevents",
            f"Prepared for {name}",
            f"A quiet move that keeps everything under control. {name} would no longer work.",
            f"A quiet move after which {name} is no longer a problem.",
            20,
            INFO,
            squares=(reply.to_square,),
        )
    ]


def _after_first(line: Line) -> Line:
    return Line(line.score, line.moves[1:])


def san_line(board: chess.Board, moves, limit: int = 8) -> list[str]:
    """Moves in normal notation, stopping at the first one that does not fit."""
    view = board.copy(stack=False)
    result = []
    for move in moves[:limit]:
        if not view.is_legal(move):
            break
        result.append(view.san_and_push(move))
    return result


# What a move does well


def merits(
    before: chess.Board, move: chess.Move, after_line: Line, grade: Grade | None = None
) -> list[Point]:
    """Reasons to play a move, most important first."""
    me = before.turn
    after = before.copy(stack=False)
    after.push(move)
    if after.is_checkmate():
        return [_checkmate(after, move)]

    if grade is Grade.FORCED:
        return [_only_move()]
    if after_line.score.mate_for(not me) is not None:
        return [_cannot_stop_mate(not me, after_line.score.mate_for(not me))]

    points = []
    mate = after_line.score.mate_for(me)
    if mate:
        points.append(_forced_mate(before, move, mate, after_line))

    motifs = find_motifs(before, move)
    offer = _quiet_sacrifice(before, after, move, after_line)
    if offer:
        motifs.append(offer)
    total, _ = settled_material(before, [move, *after_line.moves], me)
    for motif in motifs:
        point = _describe_motif(before, after, move, motif, total, after_line)
        if point:
            points.append(point)
    points += _defends(before, after, move)
    points += _promotes(after, move)
    points += _attacks(before, after, move)
    points += strategy.strengths(before, move)
    if before.is_capture(move) or after.is_check():
        points += strategy.damage(after, after_line.moves, not me, limit=3)
    if after.is_check() and not any(p.kind in _CHECKING for p in points):
        points.append(_plain_check(after, move))
    points = _tidy(points)
    if not points or points[0].weight < 25:
        points += _plan(before, move, after_line)
    if not points:
        points.append(_quiet(before))
    return points


_CHECKING = {"forced_mate", "fork", "double_check", "discovered_check", "skewer"}
# A stronger statement makes these weaker ones redundant.
_COVERS = {
    "forced_mate": {"plain_check", "threatens_mate"},
    "fork": {"attacks", "double_attack", "plain_check"},
    "skewer": {"attacks", "plain_check"},
    "traps_piece": {"attacks", "double_attack"},
    "discovered_attack": {"attacks", "double_attack"},
    "threatens_mate": {"attacks"},
    "double_attack": {"attacks"},
    "captures_attacker": {"protects"},
    "wins_material": {"saves_piece"},
    "central_piece": {"develops", "eyes_centre"},
    "eyes_centre": {"develops"},
    "outpost": {"central_piece"},
    "central_pawn": {"opens_bishop"},
    "challenges_centre": {"central_pawn", "side_pawn_centre"},
    "battery": {"open_file", "half_open_file"},
    "creates_passed_pawn": {"central_pawn"},
    "pushes_passed_pawn": {"central_pawn", "challenges_centre"},
    "recapture": {"trade", "saves_piece", "captures_attacker"},
    "removes_defender": {"attacks", "double_attack"},
    "king_stuck": {"plain_check"},
    "king_exposed": {"plain_check"},
}


def _tidy(points: list[Point]) -> list[Point]:
    """Sorts by importance and drops anything a stronger point already says."""
    points = sorted(points, key=lambda p: p.weight, reverse=True)
    kept: list[Point] = []
    hidden: set[str] = set()
    for point in points:
        if point.kind in hidden or any(point.kind == k.kind for k in kept):
            continue
        kept.append(point)
        hidden |= _COVERS.get(point.kind, set())
    return kept


def _only_move() -> Point:
    return Point(
        "only_move",
        "Only legal move",
        "This was the only legal move.",
        "The only legal move.",
        10,
        INFO,
    )


def _tricky(before: chess.Board, move: chess.Move, answer: chess.Move) -> Point:
    name = _push(before, move).san(answer)
    return Point(
        "tricky",
        "Hard to answer",
        f"Sets a problem. {name} is the only good answer, and any other is a mistake.",
        f"Hard to meet. Only {name} is good, and anything else is a mistake.",
        100,
    )


def _cannot_stop_mate(winner: chess.Color, moves: int) -> Point:
    plural = "move" if moves == 1 else "moves"
    return Point(
        "mate_unavoidable",
        "Mate is coming",
        f"Checkmate can no longer be stopped. {side(winner)} mates in {moves} {plural}.",
        f"{side(winner)} already has a forced mate in {moves}.",
        90,
        INFO,
    )


def _checkmate(after: chess.Board, move: chess.Move) -> Point:
    king = after.king(after.turn)
    loser = side(after.turn)
    own = after.occupied_co[after.turn]
    around = chess.SquareSet(chess.BB_KING_ATTACKS[king])
    piece_type = after.piece_type_at(move.to_square)
    detail = f"The king on {chess.square_name(king)} is attacked and has nowhere to go."
    if piece_type == chess.KNIGHT and len(after.checkers()) == 1 and around.issubset(own):
        detail = f"A smothered mate: {loser}'s own pieces block every escape square."
    elif (
        piece_type in (chess.ROOK, chess.QUEEN)
        and chess.square_rank(king) in (0, 7)
        and chess.square_rank(king) == chess.square_rank(move.to_square)
        and len(around & chess.SquareSet(own & after.pawns)) >= 2
    ):
        detail = f"A back-rank mate: {loser}'s own pawns block the king's escape."
    return Point(
        "checkmate",
        "Checkmate",
        f"Checkmate! {detail}",
        f"Checkmate. {detail}",
        100,
        squares=(king,),
        arrows=((move.to_square, king),),
    )


def _forced_mate(before: chess.Board, move: chess.Move, mate: int, line: Line) -> Point:
    # The engine counts from the position after the move, so include the move itself.
    moves = san_line(before, (move, *line.moves), limit=2 * mate + 1)
    shown = " ".join(moves[1:])
    plural = "move" if mate == 1 else "moves"
    return Point(
        "forced_mate",
        f"Mate in {mate}",
        f"Leads to checkmate in {mate} more {plural} whatever {side(not before.turn)} does.",
        f"Forces mate in {mate}: {shown}." if shown else f"Forces mate in {mate}.",
        96,
        squares=(before.king(not before.turn),),
    )


def _describe_motif(
    before: chess.Board,
    after: chess.Board,
    move: chess.Move,
    motif: Motif,
    total: int,
    line: Line,
) -> Point | None:
    """Turns a verified tactic into a sentence.

    `total` is the material the whole engine line wins, which stops a capture
    from being praised when the opponent wins everything back elsewhere.
    """
    enemy = not before.turn
    arrows = tuple((motif.by, t) for t in motif.targets)
    kind = motif.kind

    if kind == "wins_material":
        return _wins_material(before, move, motif, total)
    if kind == "trade":
        return _trade(before, move, motif)
    if kind == "sacrifice":
        return _sacrifice(before, move, motif, total, line)

    if kind == "fork":
        names = [_target_name(after, t) for t in motif.targets[:3]]
        listed = join_words(names)
        return Point(
            "fork",
            "Fork",
            f"Attacks the {listed} at the same time. This is called a fork, and {side(enemy)} "
            "cannot save everything.",
            f"Forks the {listed}, winning at least {material_words(motif.gain)}.",
            84 if motif.gain >= 2 else 60,
            squares=motif.targets[:3],
            arrows=arrows[:3],
        )
    if kind == "skewer":
        front, behind = motif.targets
        return Point(
            "skewer",
            "Skewer",
            f"Attacks the {_target_name(after, front)}. When it moves away, the "
            f"{piece_at(after, behind)} behind it can be taken. This is called a skewer.",
            f"Skewers the {_target_name(after, front)} and the {piece_at(after, behind)}.",
            82,
            squares=motif.targets,
            arrows=((motif.by, behind),),
        )
    if kind == "discovered_attack":
        target = motif.targets[0]
        return Point(
            "discovered_attack",
            "Discovered attack",
            f"Moving this piece uncovers the {piece_at(after, motif.by)}, which now attacks the "
            f"{piece_at(after, target)}.",
            f"Discovers an attack from the {piece_at(after, motif.by)} on the "
            f"{piece_at(after, target)}.",
            76 if motif.gain >= 2 else 52,
            squares=(target,),
            arrows=arrows,
        )
    if kind == "discovered_check":
        return Point(
            "discovered_check",
            "Discovered check",
            f"Moving this piece uncovers a check from the {piece_at(after, motif.by)}, so the "
            f"{piece_name(after, move.to_square)} gets a free move.",
            f"Discovered check from the {piece_at(after, motif.by)}.",
            64,
            squares=motif.targets,
            arrows=arrows,
        )
    if kind == "double_check":
        return Point(
            "double_check",
            "Double check",
            "Two pieces give check at once, so the king has to move.",
            "Double check: the king must move.",
            74,
            squares=motif.targets,
            arrows=tuple((c, motif.targets[0]) for c in after.checkers()),
        )
    if kind == "pin":
        pinned, behind = motif.targets
        if motif.extra["absolute"]:
            beginner = (
                f"Pins the {piece_at(after, pinned)}: it is not allowed to move, because that "
                "would expose its own king."
            )
        else:
            beginner = (
                f"Pins the {piece_at(after, pinned)}: if it moves, the more valuable "
                f"{piece_at(after, behind)} can be taken."
            )
        return Point(
            "pin",
            "Pin",
            beginner,
            f"Pins the {piece_at(after, pinned)} to the {piece_name(after, behind)}.",
            56 if motif.extra["absolute"] else 47,
            squares=(pinned, behind),
            arrows=((motif.by, behind),),
        )
    if kind == "exploits_pin":
        pinned = motif.targets[0]
        return Point(
            "exploits_pin",
            "Uses a pin",
            f"The {piece_at(after, pinned)} cannot take back, because moving it would expose its "
            "own king.",
            f"The {piece_at(after, pinned)} is pinned and cannot capture on "
            f"{chess.square_name(motif.by)}.",
            48,
            squares=(pinned,),
        )
    if kind == "removes_defender":
        target = motif.targets[0]
        return Point(
            "removes_defender",
            "Removes the defender",
            f"Takes the piece that was protecting the {piece_at(after, target)}, which can now "
            "be won.",
            f"Removes the defender of the {piece_at(after, target)}.",
            66,
            squares=(target,),
        )
    if kind == "traps_piece":
        target = motif.targets[0]
        return Point(
            "traps_piece",
            "Traps a piece",
            f"Traps the {piece_at(after, target)}: it is attacked and has no safe square to go to.",
            f"Traps the {piece_at(after, target)}.",
            79,
            squares=(target,),
            arrows=arrows,
        )
    if kind == "threatens_mate":
        mate = motif.extra["mate"]
        view = after.copy(stack=False)
        view.push(chess.Move.null())
        name = view.san(mate)
        return Point(
            "threatens_mate",
            "Threatens mate",
            f"Threatens {name}, which would be checkmate, so {side(enemy)} has to react.",
            f"Threatens {name}.",
            72,
            squares=(mate.to_square,),
            arrows=((mate.from_square, mate.to_square),),
        )
    return None


def _target_name(board: chess.Board, square: chess.Square) -> str:
    return "king" if board.piece_type_at(square) == chess.KING else piece_at(board, square)


def _wins_material(before: chess.Board, move: chess.Move, motif: Motif, total: int) -> Point | None:
    victim = motif.targets[0]
    taken = chess.piece_name(motif.extra["taken"])
    where = chess.square_name(victim)
    pawn = motif.extra["taken"] == chess.PAWN
    if motif.extra["recapture"]:
        return _takes_back(motif)
    if total <= 0:
        return Point(
            "captures",
            f"Takes a {taken}",
            f"Takes the {taken} on {where}, though {side(not before.turn)} gets the material back.",
            f"Captures the {taken} on {where}, with material evening out afterwards.",
            32,
            squares=(victim,),
        )
    if motif.extra["undefended"]:
        beginner = f"Takes the {taken} on {where} for free. Nothing was protecting it."
        intermediate = f"Wins the undefended {taken} on {where}."
    else:
        attacker = chess.piece_name(motif.extra["with"])
        if attacker == taken or motif.extra["with"] == chess.KING:
            beginner = f"Wins the {taken} on {where}: it was attacked more times than defended."
        else:
            beginner = (
                f"Wins the {taken} on {where} and only risks the {attacker}, which is worth less."
            )
        intermediate = f"Wins material on {where}: the {taken} was not adequately protected."
    weight = 50 if pawn else 70 + min(12, motif.gain * 2)
    return Point(
        "wins_material",
        f"Wins a {taken}",
        beginner,
        intermediate,
        weight,
        squares=(victim,),
        arrows=((move.from_square, victim),),
    )


def _takes_back(motif: Motif) -> Point:
    taken, given = motif.extra["taken"], motif.extra["given"]
    where = chess.square_name(motif.targets[0])
    got, lost = chess.piece_name(taken), chess.piece_name(given)
    if VALUE[taken] == VALUE[given]:
        tail = ", so the trade is even"
    elif VALUE[taken] > VALUE[given]:
        tail = f", winning a {got} for a {lost}"
    else:
        tail = f", getting a {got} back for the {lost}"
    return Point(
        "recapture",
        "Takes back",
        f"Takes back on {where}{tail}.",
        f"Recaptures on {where}{tail}.",
        54,
        squares=motif.targets,
    )


def _trade(before: chess.Board, move: chess.Move, motif: Motif) -> Point | None:
    taken, using = motif.extra["taken"], motif.extra["with"]
    where = chess.square_name(motif.targets[0])
    name = chess.piece_name(taken)
    if motif.extra["recapture"]:
        return _takes_back(motif)
    if taken == using:
        beginner = f"Offers an even trade of {name}s on {where}."
        intermediate = f"Trades {name}s on {where}."
        label = f"Trades {name}s"
    else:
        beginner = f"Trades the {chess.piece_name(using)} for the {name}, which are worth the same."
        intermediate = f"Exchanges the {chess.piece_name(using)} for the {name} on {where}."
        label = "Even trade"
    weight = 30
    if taken != chess.PAWN and strategy.is_ahead(before, before.turn):
        beginner += " When you are ahead, trading pieces makes the win simpler."
        intermediate += " Simplifying suits the side with extra material."
        weight = 45
    return Point("trade", label, beginner, intermediate, weight, squares=motif.targets)


def _quiet_sacrifice(
    before: chess.Board, after: chess.Board, move: chess.Move, line: Line
) -> Motif | None:
    """A piece put where it can be taken, without capturing anything, that still works."""
    if before.is_capture(move) or line.score.win_chance(before.turn) < 50:
        return None
    offered = winnable(after, after.turn).get(move.to_square, 0)
    if offered < 2 or offered <= winnable(before, after.turn).get(move.from_square, 0):
        return None
    using = after.piece_type_at(move.to_square)
    return Motif("sacrifice", move.to_square, (move.to_square,), -offered, {"with": using})


def _sacrifice(
    before: chess.Board, move: chess.Move, motif: Motif, total: int, line: Line
) -> Point | None:
    using = chess.piece_name(motif.extra["with"])
    where = chess.square_name(motif.targets[0])
    me = before.turn
    reply = line.moves[0] if line.moves else None
    if reply and reply.to_square == move.to_square and len(line.moves) > 1:
        moves = san_line(before, (move, *line.moves), limit=5)
        shown = " ".join(moves[1:])
        beginner = f"Gives up the {using} on purpose. If it is taken, {moves[2]} is the follow-up."
        intermediate = f"Sacrifices the {using} on {where}, with the idea {shown}."
    else:
        beginner = f"Offers the {using} on {where}. The best reply is to leave it alone."
        intermediate = f"Offers the {using} on {where}, and declining is best."
    if line.score.mate_for(me) is None and total >= 1:
        beginner += " It wins back more than it gives."
        intermediate += " The material comes back with interest."
    return Point(
        "sacrifice",
        "Sacrifice",
        beginner,
        intermediate,
        # Before "leads to mate", because giving up the piece is the surprising part.
        97 if line.score.mate_for(me) else 86,
        squares=(move.to_square,),
    )


def _defends(before: chess.Board, after: chess.Board, move: chess.Move) -> list[Point]:
    """Threats that existed before the move and are gone after it."""
    me, enemy = before.turn, not before.turn
    points = []

    if not before.is_check():
        threats = mates_in_one(before, enemy)
        if threats and not after.is_check() and not mates_in_one(after, enemy):
            threat = threats[0]
            view = before.copy(stack=False)
            view.push(chess.Move.null())
            name = view.san(threat)
            points.append(
                Point(
                    "stops_mate",
                    "Stops mate",
                    f"Stops {side(enemy)}'s threat of {name}, which would have been checkmate.",
                    f"Parries the threat of {name}.",
                    78,
                    squares=(threat.to_square,),
                )
            )

    if before.is_check() or after.is_check():
        return points
    old, new = winnable(before, enemy), winnable(after, enemy)
    moved = move.from_square
    if old.get(moved, 0) >= 1 and before.piece_type_at(moved) != chess.PAWN:
        if new.get(move.to_square, 0) == 0 and not before.is_capture(move):
            points.append(
                Point(
                    "saves_piece",
                    "Moves to safety",
                    f"Moves the {piece_name(before, moved)} out of danger. It was attacked on "
                    f"{chess.square_name(moved)}.",
                    f"Rescues the attacked {piece_name(before, moved)}.",
                    46 + 2 * min(5, old[moved]),
                    squares=(move.to_square,),
                )
            )
    saved = [s for s in old if s != moved and s not in new and after.color_at(s) == me]
    if saved:
        square = max(saved, key=lambda s: old[s])
        what = piece_at(after, square)
        if before.is_capture(move) and move.to_square in before.attackers(enemy, square):
            points.append(
                Point(
                    "captures_attacker",
                    "Takes the attacker",
                    f"Takes the piece that was attacking the {what}.",
                    f"Eliminates the attacker of the {what}.",
                    33,
                    squares=(square,),
                )
            )
        else:
            points.append(
                Point(
                    "protects",
                    "Protects a piece",
                    f"Protects the {what}, which was in danger of being taken.",
                    f"Defends the {what}.",
                    38 + 3 * min(5, old[square]),
                    squares=(square,),
                )
            )
    freed = [
        s
        for s in chess.SquareSet(before.occupied_co[me] & ~before.pawns & ~before.kings)
        if s != moved
        and before.is_pinned(me, s)
        and after.color_at(s) == me
        and not after.is_pinned(me, s)
    ]
    if freed:
        points.append(
            Point(
                "breaks_pin",
                "Breaks a pin",
                f"Frees the {piece_at(after, freed[0])}, which was pinned and could not move.",
                f"Unpins the {piece_at(after, freed[0])}.",
                43,
                squares=(freed[0],),
            )
        )
    return points


def _promotes(after: chess.Board, move: chess.Move) -> list[Point]:
    if not move.promotion:
        return []
    name = chess.piece_name(move.promotion)
    return [
        Point(
            "promotes",
            f"New {name}",
            f"The pawn reaches the last row and becomes a {name}.",
            f"Promotes to a {name}.",
            88,
            squares=(move.to_square,),
        )
    ]


def _attacks(before: chess.Board, after: chess.Board, move: chess.Move) -> list[Point]:
    """Something that was safe before the move and can be won after it."""
    me, enemy = before.turn, not before.turn
    replies = winnable(after, enemy)
    if before.is_check() or after.is_check() or replies.get(move.to_square):
        return []
    old, new = winnable(before, me), winnable(after, me)
    counter = max(replies.values(), default=0)
    fresh = {s: g for s, g in new.items() if g > old.get(s, 0) and g >= counter}
    ranked = sorted(fresh, key=lambda s: (fresh[s], worth(after.piece_type_at(s))), reverse=True)
    if not ranked or (len(ranked) == 1 and fresh[ranked[0]] == counter):
        return []

    def attacker_of(square: chess.Square) -> chess.Square:
        attackers = after.attackers(me, square)
        return move.to_square if move.to_square in attackers else next(iter(attackers))

    if len(ranked) > 1 and forced_gain(after, me) > 0:
        pair = ranked[:2]
        names = join_words([piece_at(after, s) for s in pair])
        return [
            Point(
                "double_attack",
                "Double attack",
                f"Attacks the {names} at once, and {side(enemy)} cannot protect both.",
                f"Double attack on the {names}.",
                50 + 2 * min(8, fresh[pair[1]]),
                squares=tuple(pair),
                arrows=tuple((attacker_of(s), s) for s in pair),
            )
        ]
    square = ranked[0]
    pawn = after.piece_type_at(square) == chess.PAWN
    return [
        Point(
            "attacks",
            f"Attacks a {piece_name(after, square)}",
            f"Attacks the {piece_at(after, square)}, which {side(enemy)} now has to deal with.",
            f"Threatens to win the {piece_at(after, square)}.",
            31 if pawn else 42 + min(6, fresh[square]),
            squares=(square,),
            arrows=((attacker_of(square), square),),
        )
    ]


def _plain_check(after: chess.Board, move: chess.Move) -> Point:
    king = after.king(after.turn)
    return Point(
        "plain_check",
        "Check",
        f"Gives check, so {side(after.turn)} has to respond to it straight away.",
        "Gives check.",
        28,
        squares=(king,),
        arrows=((move.to_square, king),),
    )


def _plan(before: chess.Board, move: chess.Move, line: Line) -> list[Point]:
    """For quiet moves, looks at what the engine wants to do next."""
    if len(line.moves) < 2:
        return []
    view = before.copy(stack=False)
    view.push(move)
    if not view.is_legal(line.moves[0]):
        return []
    view.push(line.moves[0])
    follow_up = line.moves[1]
    if not view.is_legal(follow_up) or view.is_capture(line.moves[0]):
        return []
    name = view.san(follow_up)
    motifs = [
        point
        for motif in find_motifs(view, follow_up)
        if motif.kind not in ("trade", "sacrifice", "wins_material")
        for point in [_describe_motif(view, _push(view, follow_up), follow_up, motif, 0, line)]
        if point
    ]
    ideas = _tidy(motifs + strategy.strengths(view, follow_up))
    if not ideas or ideas[0].weight < 28:
        return []
    idea = ideas[0]
    return [
        Point(
            "prepares",
            f"Prepares {name}",
            f"A quiet move that prepares {name}. {idea.beginner}",
            f"Prepares {name}. {idea.intermediate}",
            26,
            squares=idea.squares,
            arrows=((follow_up.from_square, follow_up.to_square),),
        )
    ]


def _push(board: chess.Board, move: chess.Move) -> chess.Board:
    view = board.copy(stack=False)
    view.push(move)
    return view


def _quiet(before: chess.Board) -> Point:
    if before.is_check():
        return Point(
            "answers_check",
            "Gets out of check",
            "Gets the king out of check without giving anything away.",
            "Meets the check without conceding anything.",
            20,
            INFO,
        )
    return Point(
        "quiet",
        "Quiet move",
        "A quiet move. It makes no direct threat, but it keeps everything under control.",
        "A quiet move that keeps the balance without creating a direct threat.",
        10,
        INFO,
    )


# What a move does badly


def problems(before: chess.Board, move: chess.Move, best: Line, played: Line) -> list[Point]:
    """Reasons a move is weak, most important first."""
    me, enemy = before.turn, not before.turn
    after = _push(before, move)
    points = []

    mated_in = played.score.mate_for(enemy)
    if mated_in is not None and best.score.mate_for(enemy) is None:
        points.append(_allows_mate(after, mated_in, played))

    had_mate = best.score.mate_for(me)
    if had_mate and played.score.mate_for(me) is None:
        points.append(_misses_mate(before, best, had_mate))

    lost, steps = settled_material(before, [move, *played.moves], me)
    could_have, _ = settled_material(before, list(best.moves), me)
    drop = best.score.pawns_for(me) - played.score.pawns_for(me)
    if played.moves and lost < 0 and drop >= 50 * -lost:
        points.append(_loses_material(before, after, move, played, -lost, steps))
    elif played.moves and not points:
        tactic = _allows_tactic(after, played, 62)
        if tactic:
            points.append(tactic)

    if not had_mate and could_have >= 1 and could_have > max(lost, 0):
        missed = _misses_win(before, move, best, could_have)
        if missed:
            points.append(missed)

    points += _ignores_mate_threat(before, after, move, points)
    if move.promotion and move.promotion != chess.QUEEN:
        points.append(_underpromotes(move))
    if not points or max(p.weight for p in points) < 60:
        points += [_as_problem(p, after, played) for p in strategy.damage(after, played.moves, me)]
        points += strategy.weaknesses(before, move)
    points = _tidy(points)
    if not points:
        points = _slow_problem(before, after, move, best, played)
    return points


def _underpromotes(move: chess.Move) -> Point:
    name = chess.piece_name(move.promotion)
    return Point(
        "underpromotes",
        f"Only a {name}",
        f"Turns the pawn into a {name}. A queen is worth much more and was just as possible.",
        f"Underpromotes to a {name} without a reason.",
        85,
        BAD,
        squares=(move.to_square,),
    )


def _as_problem(point: Point, after: chess.Board, played: Line) -> Point:
    """Words a point about the opponent's line as something this move allowed."""
    first = after.san(played.moves[0])
    return replace(
        point,
        tone=BAD,
        beginner=f"After {first}, {point.beginner}",
        intermediate=f"After {first}, {point.intermediate}",
        arrows=((played.moves[0].from_square, played.moves[0].to_square),),
    )


def _allows_mate(after: chess.Board, moves: int, played: Line) -> Point:
    enemy = after.turn
    first = after.san(played.moves[0]) if played.moves else ""
    line = " ".join(san_line(after, played.moves, limit=2 * moves - 1))
    if moves <= 1:
        beginner = f"This allows {first}, which is checkmate."
        intermediate = f"Allows {first}."
    else:
        beginner = (
            f"This lets {side(enemy)} force checkmate in {moves} moves, starting with {first}."
        )
        intermediate = f"Allows a forced mate in {moves}: {line}."
    arrows = ((played.moves[0].from_square, played.moves[0].to_square),) if played.moves else ()
    return Point(
        "allows_mate",
        "Allows mate" if moves <= 1 else f"Allows mate in {moves}",
        beginner,
        intermediate,
        100,
        BAD,
        squares=(after.king(not enemy),),
        arrows=arrows,
    )


def _misses_mate(before: chess.Board, best: Line, moves: int) -> Point:
    first = before.san(best.moves[0])
    line = " ".join(san_line(before, best.moves, limit=2 * moves - 1))
    if moves == 1:
        beginner = f"There was checkmate on the board: {first}."
        intermediate = f"Misses {first}."
    else:
        beginner = f"There was a forced checkmate in {moves} moves, starting with {first}."
        intermediate = f"Misses a forced mate in {moves}: {line}."
    return Point(
        "misses_mate",
        "Misses mate" if moves == 1 else f"Misses mate in {moves}",
        beginner,
        intermediate,
        92,
        BAD,
        squares=(best.moves[0].to_square,),
    )


def _loses_material(
    before: chess.Board,
    after: chess.Board,
    move: chess.Move,
    played: Line,
    cost: int,
    steps: int,
) -> Point:
    """Finds out how the opponent wins material and says so."""
    enemy = not before.turn
    reply = played.moves[0]
    weight = 68 + min(20, 3 * cost)

    if after.is_capture(reply) and exchange_value(after, reply) > 0:
        return _loses_piece(before, after, move, reply, weight)

    tactic = _allows_tactic(after, played, weight)
    if tactic:
        return tactic

    line = san_line(after, played.moves, limit=max(1, steps - 1))
    first = line[0]
    amount = material_words(cost)
    capture = _biggest_capture(after, played.moves[:steps], enemy)
    detail = f" The key capture is {capture}." if capture and capture != first else ""
    return Point(
        "loses_material",
        "Loses material",
        f"After {first}, {side(enemy)} wins {amount} within a few moves.{detail}",
        f"Loses {amount} to {' '.join(line)}.",
        weight,
        BAD,
        squares=(reply.to_square,),
        arrows=((reply.from_square, reply.to_square),),
    )


def _biggest_capture(board: chess.Board, line, color: chess.Color) -> str | None:
    """The capture in a line that takes the most valuable piece for `color`."""
    view = board.copy(stack=False)
    best, best_value = None, 0
    for move in line:
        if not view.is_legal(move):
            break
        if view.turn == color and view.is_capture(move):
            value = VALUE[captured_piece(view, move)]
            if value > best_value:
                best, best_value = view.san(move), value
        view.push(move)
    return best


def _loses_piece(
    before: chess.Board, after: chess.Board, move: chess.Move, reply: chess.Move, weight: int
) -> Point:
    """The opponent simply captures something. Says which piece and why it was loose."""
    me, enemy = before.turn, not before.turn
    victim = reply.to_square
    if after.is_en_passant(reply):
        victim = chess.square(
            chess.square_file(reply.to_square), chess.square_rank(reply.from_square)
        )
    what = piece_at(after, victim)
    name = piece_name(after, victim)
    san = after.san(reply)
    net = exchange_value(after, reply)
    attacker = piece_name(after, reply.from_square)
    if net < VALUE[after.piece_type_at(victim)] and not (
        worth(after.piece_type_at(reply.from_square)) < worth(after.piece_type_at(victim))
    ):
        # The captures on this square go both ways and end slightly down.
        amount = material_words(net)
        square = chess.square_name(victim)
        return Point(
            "loses_exchange",
            f"Loses {amount}" if net <= 2 else "Loses material",
            f"{side(enemy)} plays {san}, and once the captures on {square} are over {side(me)} is "
            f"{amount} down.",
            f"The exchanges on {square} after {san} cost {amount}.",
            weight,
            BAD,
            squares=(victim,),
            arrows=((reply.from_square, victim),),
        )
    if not after.attackers(me, victim):
        because = "nothing protects it"
    elif worth(after.piece_type_at(reply.from_square)) < worth(after.piece_type_at(victim)):
        because = f"it can be taken by a {attacker}, which is worth less"
    else:
        because = "it cannot be defended enough times"
    arrows = ((reply.from_square, victim),)
    common = {"tone": BAD, "squares": (victim,), "arrows": arrows}

    if victim == move.to_square:
        if before.is_capture(move):
            taken = chess.piece_name(captured_piece(before, move))
            return Point(
                "bad_capture",
                f"Loses the {name}",
                f"Takes the {taken}, but {san} takes the {name} back, and the {name} is worth more.",
                f"The {taken} was protected: {san} wins the {name}.",
                weight,
                **common,
            )
        return Point(
            "hangs_piece",
            f"Loses the {name}",
            f"Puts the {name} on {chess.square_name(victim)}, where {side(enemy)} can win it with "
            f"{san}: {because}.",
            f"Drops the {name} to {san}.",
            weight,
            **common,
        )
    if victim in winnable(before, enemy):
        return Point(
            "ignores_threat",
            f"Leaves the {name}",
            f"The {what} was already under attack, and this move does nothing about it. "
            f"{san} wins it.",
            f"Ignores the threat to the {what}: {san} wins it.",
            weight,
            **common,
        )
    if move.from_square in before.attackers(me, victim) and move.to_square not in after.attackers(
        me, victim
    ):
        moved = piece_name(before, move.from_square)
        return Point(
            "abandons_piece",
            f"Leaves the {name}",
            f"The {moved} was protecting the {what}. Now that it has moved, {san} wins it.",
            f"The {moved} abandons the {what}, and {san} wins it.",
            weight,
            **common,
        )
    if move.from_square in chess.SquareSet.between(reply.from_square, victim):
        return Point(
            "opens_line",
            f"Exposes the {name}",
            f"Moving away opens a line for the {piece_at(after, reply.from_square)}, and {san} "
            f"wins the {name}.",
            f"Opens a line against the {what}: {san} wins it.",
            weight,
            **common,
        )
    return Point(
        "hangs_piece",
        f"Loses the {name}",
        f"This leaves the {what} in danger: {because}. {san} wins it.",
        f"Leaves the {what} loose: {san} wins it.",
        weight,
        **common,
    )


_ALLOWED = {
    "fork": ("allows_fork", "Allows a fork"),
    "skewer": ("allows_skewer", "Allows a skewer"),
    "discovered_attack": ("allows_discovery", "Allows a discovered attack"),
    "discovered_check": ("allows_discovery", "Allows a discovered check"),
    "double_check": ("allows_discovery", "Allows a double check"),
    "traps_piece": ("gets_trapped", "Gets a piece trapped"),
    "threatens_mate": ("allows_attack", "Allows a mating attack"),
    "pin": ("allows_pin", "Allows a pin"),
    "removes_defender": ("allows_removal", "Loses a defender"),
}


def _allows_tactic(after: chess.Board, played: Line, weight: int) -> Point | None:
    """Describes the opponent's best reply if it is a tactic."""
    reply = played.moves[0]
    enemy = after.turn
    total, _ = settled_material(after, list(played.moves), enemy)
    motifs = [m for m in find_motifs(after, reply) if m.kind in _ALLOWED]
    if not motifs:
        return None
    replied = _push(after, reply)
    described = [
        (_describe_motif(after, replied, reply, m, total, _after_first(played)), m) for m in motifs
    ]
    described = [(p, m) for p, m in described if p]
    if not described:
        return None
    point, motif = max(described, key=lambda item: item[0].weight)
    kind, label = _ALLOWED[motif.kind]
    san = after.san(reply)
    quiet = motif.kind in ("pin", "threatens_mate")
    return Point(
        kind,
        label,
        f"This allows {san}. {point.beginner}",
        f"Allows {san}. {point.intermediate}",
        min(weight, 58) if quiet else weight,
        BAD,
        squares=point.squares,
        arrows=((reply.from_square, reply.to_square), *point.arrows),
    )


def _misses_win(before: chess.Board, move: chess.Move, best: Line, could_have: int) -> Point | None:
    """The best move won something and the played move did not."""
    best_move = best.moves[0]
    reasons = merits(before, best_move, _after_first(best))
    tactical = [
        r
        for r in reasons
        if r.kind
        in {
            "wins_material",
            "fork",
            "skewer",
            "discovered_attack",
            "discovered_check",
            "double_check",
            "traps_piece",
            "removes_defender",
            "promotes",
            "sacrifice",
        }
    ]
    san = before.san(best_move)
    amount = material_words(could_have)
    if tactical and tactical[0].kind == "wins_material":
        victim = tactical[0].squares[0]
        kind, label = "misses_capture", f"Misses a free {piece_name(before, victim)}"
        if before.piece_at(victim) is None:
            return None
        text = f"{san} would have won the {piece_at(before, victim)}."
    elif tactical and tactical[0].kind != "promotes":
        kind, label = f"misses_{tactical[0].kind}", f"Misses a {tactical[0].label.lower()}"
        text = f"{san} was a chance to win {amount}."
    else:
        kind, label = "misses_win", "Misses a chance"
        text = f"{san} would have won {amount}."
    return Point(
        kind,
        label,
        f"Misses a chance. {text}",
        text,
        55 + min(12, 2 * could_have),
        BAD,
        squares=(best_move.to_square,),
    )


def _ignores_mate_threat(
    before: chess.Board, after: chess.Board, move: chess.Move, points: list[Point]
) -> list[Point]:
    """Checks whether the mate that follows was already threatened."""
    if not any(p.kind == "allows_mate" and p.label == "Allows mate" for p in points):
        return []
    if before.is_check():
        return []
    threats = mates_in_one(before, after.turn)
    if not threats:
        return []
    view = before.copy(stack=False)
    view.push(chess.Move.null())
    name = view.san(threats[0])
    return [
        Point(
            "ignores_threat",
            "Ignores a threat",
            f"{name} was already threatened before this move, so it had to be stopped.",
            f"{name} was already threatened and needed a defence.",
            90,
            BAD,
            squares=(threats[0].to_square,),
        )
    ]


def _slow_problem(
    before: chess.Board, after: chess.Board, move: chess.Move, best: Line, played: Line
) -> list[Point]:
    """No tactic behind it: the move is just less useful than it could have been.

    Either the best move did something this one does not, or the opponent gets a
    strong reply. Whichever is the bigger idea is the one worth telling.
    """
    enemy = after.turn
    missed = _strongest_idea(before, best, {p.kind for p in merits(before, move, played)})
    takes_back = before.is_capture(move) and any(
        reply.to_square == move.to_square for reply in played.moves[:1]
    )
    allowed = None if takes_back else _strongest_idea(after, played)
    if missed and (allowed is None or missed.weight >= allowed.weight):
        name = before.san(best.moves[0])
        first = best.moves[0]
        return [
            Point(
                "misses_idea",
                f"Misses {name}",
                f"No material is lost at once, but this misses {name}. {missed.beginner}",
                f"Misses {name}. {missed.intermediate}",
                20,
                BAD,
                squares=missed.squares,
                arrows=((first.from_square, first.to_square),),
            )
        ]
    if allowed:
        reply = played.moves[0]
        san = after.san(reply)
        return [
            Point(
                "helps_opponent",
                "Helps the opponent",
                f"No material is lost at once, but {side(enemy)} gets a useful reply in {san}. "
                f"{allowed.beginner}",
                f"Allows the useful {san}. {allowed.intermediate}",
                20,
                BAD,
                squares=allowed.squares,
                arrows=((reply.from_square, reply.to_square),),
            )
        ]
    me = before.turn
    end, target = _end_of(after, played.moves), _end_of(before, best.moves)
    swing = _activity_lead(target, me) - _activity_lead(end, me)
    if swing >= 10:
        return [
            Point(
                "passive",
                "Pieces less active",
                f"No material is lost, but {side(enemy)}'s pieces end up with much more freedom "
                "than after the best move.",
                f"Concedes activity: {side(enemy)}'s pieces come out clearly more active than after "
                f"{before.san(best.moves[0])}.",
                15,
                BAD,
            )
        ]
    return [
        Point(
            "slow",
            "Misses something better",
            "No material is lost at once, but the best move would have done much more.",
            "No immediate refutation, but it concedes ground compared with the best move.",
            10,
            BAD,
        )
    ]


_NOT_IDEAS = {"recapture", "trade", "captures", "quiet", "prepares", "answers_check", "plain_check"}


def _strongest_idea(board: chess.Board, line: Line, ignore: set[str] = frozenset()) -> Point | None:
    if not line.moves:
        return None
    ideas = merits(board, line.moves[0], _after_first(line))
    ideas = [p for p in ideas if p.kind not in _NOT_IDEAS | ignore and p.weight >= 28]
    return ideas[0] if ideas else None


def _end_of(board: chess.Board, moves, limit: int = 8) -> chess.Board:
    view = board.copy(stack=False)
    for move in moves[:limit]:
        if not view.is_legal(move):
            break
        view.push(move)
    return view


def _activity_lead(board: chess.Board, color: chess.Color) -> int:
    return strategy.activity(board, color) - strategy.activity(board, not color)
