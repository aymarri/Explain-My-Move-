"""Finds the tactics in a move and checks that each one really works.

Every detector answers a question about one move in one position. A pattern is
only reported when the capture sequences behind it hold up: a knight touching
two defended pawns is not a fork, and a pin that was already on the board is
not credited to the move that was just played.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import chess

from .exchange import (
    VALUE,
    best_exchange,
    captured_piece,
    exchange_value,
    forced_gain,
    mates_in_one,
    winnable,
    with_turn,
    worth,
)

SLIDERS = (chess.BISHOP, chess.ROOK, chess.QUEEN)
NEEDS_PROOF = {"fork", "skewer", "discovered_attack", "removes_defender", "traps_piece"}


@dataclass(frozen=True)
class Motif:
    """One tactical fact about a move.

    `by` is the square of the piece doing the work and `targets` are the squares
    it works against, most important first. `gain` is the material at stake.
    """

    kind: str
    by: chess.Square
    targets: tuple[chess.Square, ...] = ()
    gain: int = 0
    extra: dict = field(default_factory=dict, compare=False)


def find_motifs(before: chess.Board, move: chess.Move) -> list[Motif]:
    """All verified tactics created by playing `move` in `before`."""
    after = before.copy(stack=False)
    after.push(move)
    if after.is_checkmate():
        return [Motif("checkmate", move.to_square, (after.king(after.turn),))]

    mover = before.turn
    found = [
        capture(before, move),
        double_check(before, after, move),
        fork(after, move.to_square),
        discovered_attack(before, after, move),
        skewer(after, move.to_square),
        pin(before, after, move),
        exploits_pin(after, move.to_square),
        removes_defender(before, after, move),
        traps_piece(before, after, mover),
        threatens_mate(before, after, mover),
    ]
    found = [motif for motif in found if motif]
    if any(motif.kind in NEEDS_PROOF for motif in found):
        # Only claim these when no reply gets the opponent out of trouble.
        proven = forced_gain(after, mover)
        found = [
            replace(m, gain=min(m.gain, proven)) if m.kind in NEEDS_PROOF else m
            for m in found
            if m.kind not in NEEDS_PROOF or proven > 0
        ]
    return found


def capture(before: chess.Board, move: chess.Move) -> Motif | None:
    """Classifies a capture as winning material, an even trade or a sacrifice."""
    taken = captured_piece(before, move)
    if taken is None:
        return None
    victim = move.to_square
    if before.is_en_passant(move):
        victim = chess.square(
            chess.square_file(move.to_square), chess.square_rank(move.from_square)
        )
    gain = exchange_value(before, move)
    undefended = not _can_recapture(before, move)
    given = _just_lost(before, move)
    extra = {
        "taken": taken,
        "with": before.piece_type_at(move.from_square),
        "undefended": undefended,
        "recapture": given is not None,
        "given": given,
    }
    kind = "wins_material" if gain > 0 else "trade" if gain == 0 else "sacrifice"
    return Motif(kind, move.to_square, (victim,), gain, extra)


def _can_recapture(before: chess.Board, move: chess.Move) -> bool:
    before.push(move)
    try:
        return any(before.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square]))
    finally:
        before.pop()


def _just_lost(before: chess.Board, move: chess.Move) -> chess.PieceType | None:
    """If this move takes back, the piece the opponent captured a moment ago."""
    if not before.move_stack:
        return None
    last = before.peek()
    if last.to_square != move.to_square:
        return None
    previous = before.copy(stack=1)
    previous.pop()
    return captured_piece(previous, last) if previous.is_capture(last) else None


def double_check(before: chess.Board, after: chess.Board, move: chess.Move) -> Motif | None:
    if len(after.checkers()) < 2:
        return None
    return Motif("double_check", move.to_square, (after.king(after.turn),))


def _is_safe(after: chess.Board, square: chess.Square) -> bool:
    """True if the opponent, who is to move, cannot win material on `square`."""
    return best_exchange(after, square) == 0


def _targets_of(after: chess.Board, square: chess.Square) -> list[tuple[chess.Square, int]]:
    """Enemy pieces that the piece on `square` could profitably take next move.

    The king counts as a target when it is in check. Pieces that could simply
    take the attacker for an even trade do not count as being under threat.
    """
    attacker = after.piece_at(square)
    if attacker is None:
        return []
    mine = attacker.color
    view = with_turn(after, mine)
    targets = []
    for target in after.attacks(square) & after.occupied_co[not mine]:
        piece_type = after.piece_type_at(target)
        if piece_type == chess.KING:
            targets.append((target, worth(chess.KING)))
            continue
        strike = _capture_move(view, square, target)
        if strike is None:
            continue
        gain = exchange_value(view, strike)
        if gain <= 0:
            continue
        hits_back = square in after.attacks(target)
        if hits_back and worth(piece_type) <= worth(attacker.piece_type):
            continue
        targets.append((target, gain))
    targets.sort(key=lambda t: t[1], reverse=True)
    return targets


def _capture_move(
    view: chess.Board, from_square: chess.Square, to_square: chess.Square
) -> chess.Move | None:
    return next(
        view.generate_legal_captures(chess.BB_SQUARES[from_square], chess.BB_SQUARES[to_square]),
        None,
    )


def fork(after: chess.Board, square: chess.Square) -> Motif | None:
    """One piece attacks two or more things that cannot all be saved."""
    if not _is_safe(after, square):
        return None
    targets = [
        (target, gain)
        for target, gain in _targets_of(after, square)
        if after.piece_type_at(target) != chess.PAWN
    ]
    if len(targets) < 2:
        return None
    # The opponent saves the most valuable target, so the prize is the next one.
    return Motif("fork", square, tuple(t for t, _ in targets), targets[1][1])


def discovered_attack(before: chess.Board, after: chess.Board, move: chess.Move) -> Motif | None:
    """Moving one piece opens the line of another, which now attacks something."""
    if before.is_castling(move):
        return None
    mine = before.turn
    best = None
    for slider in chess.SquareSet(after.occupied_co[mine]):
        if slider == move.to_square or after.piece_type_at(slider) not in SLIDERS:
            continue
        opened = after.attacks(slider) & ~before.attacks(slider) & after.occupied_co[not mine]
        for target in opened:
            if move.from_square not in chess.SquareSet.between(slider, target):
                continue
            piece_type = after.piece_type_at(target)
            if piece_type == chess.KING:
                return Motif("discovered_check", slider, (target,), 0, {"moved": move.to_square})
            strike = _capture_move(with_turn(after, mine), slider, target)
            gain = exchange_value(with_turn(after, mine), strike) if strike else 0
            if gain > 0 and piece_type != chess.PAWN and (best is None or gain > best.gain):
                best = Motif(
                    "discovered_attack", slider, (target,), gain, {"moved": move.to_square}
                )
    return best


def _pieces_on_ray(
    board: chess.Board, origin: chess.Square, first: chess.Square
) -> chess.Square | None:
    """The next occupied square behind `first`, seen from `origin`."""
    file_step = _sign(chess.square_file(first) - chess.square_file(origin))
    rank_step = _sign(chess.square_rank(first) - chess.square_rank(origin))
    file, rank = chess.square_file(first) + file_step, chess.square_rank(first) + rank_step
    while 0 <= file <= 7 and 0 <= rank <= 7:
        square = chess.square(file, rank)
        if board.piece_at(square):
            return square
        file, rank = file + file_step, rank + rank_step
    return None


def _sign(n: int) -> int:
    return (n > 0) - (n < 0)


def skewer(after: chess.Board, square: chess.Square) -> Motif | None:
    """A valuable piece must step aside and exposes a piece behind it."""
    piece = after.piece_at(square)
    if piece is None or piece.piece_type not in SLIDERS or not _is_safe(after, square):
        return None
    best = None
    for front in after.attacks(square) & after.occupied_co[not piece.color]:
        behind = _pieces_on_ray(after, square, front)
        if behind is None or after.color_at(behind) == piece.color:
            continue
        front_type, behind_type = after.piece_type_at(front), after.piece_type_at(behind)
        if behind_type in (chess.PAWN, chess.KING) or worth(front_type) < worth(behind_type):
            continue
        if front_type == chess.PAWN:
            continue
        must_move = front_type == chess.KING or worth(front_type) > worth(piece.piece_type)
        if not must_move:
            continue
        gain = _gain_behind(after, square, front, behind)
        if gain > 0 and (best is None or gain > best.gain):
            best = Motif("skewer", square, (front, behind), gain)
    return best


def _gain_behind(
    board: chess.Board, slider: chess.Square, front: chess.Square, behind: chess.Square
) -> int:
    """What the slider wins on `behind` if the piece on `front` steps off the line."""
    view = board.copy(stack=False)
    view.turn = board.color_at(slider)
    view.ep_square = None
    front_piece = view.remove_piece_at(front)
    if front_piece.piece_type == chess.KING:
        # The king may stay close enough to guard the piece, so look at where it can go.
        guards = [
            m.to_square
            for m in board.legal_moves
            if m.from_square == front and chess.square_distance(m.to_square, behind) <= 1
        ]
        if guards:
            return max(0, VALUE[board.piece_type_at(behind)] - VALUE[board.piece_type_at(slider)])
    strike = _capture_move(view, slider, behind)
    return exchange_value(view, strike) if strike else 0


def pin(before: chess.Board, after: chess.Board, move: chess.Move) -> Motif | None:
    """A new pin: the piece cannot move without exposing something worth more."""
    mine = before.turn
    best = None
    for slider in chess.SquareSet(after.occupied_co[mine]):
        slider_type = after.piece_type_at(slider)
        if slider_type not in SLIDERS or not _is_safe(after, slider):
            continue
        for pinned in after.attacks(slider) & after.occupied_co[not mine]:
            pinned_type = after.piece_type_at(pinned)
            if pinned_type in (chess.PAWN, chess.KING):
                continue
            behind = _pieces_on_ray(after, slider, pinned)
            if behind is None or after.color_at(behind) == mine:
                continue
            behind_type = after.piece_type_at(behind)
            absolute = behind_type == chess.KING
            if not absolute and not (
                worth(behind_type) > worth(pinned_type) and worth(behind_type) > worth(slider_type)
            ):
                continue
            if _pinned_before(before, move, slider, pinned, behind):
                continue
            if slider in after.attacks(pinned) and worth(pinned_type) >= worth(slider_type):
                continue  # it can just capture the pinning piece
            motif = Motif(
                "pin",
                slider,
                (pinned, behind),
                0,
                {"absolute": absolute, "weight": worth(pinned_type) + (5 if absolute else 0)},
            )
            if best is None or motif.extra["weight"] > best.extra["weight"]:
                best = motif
    return best


def _pinned_before(
    before: chess.Board,
    move: chess.Move,
    slider: chess.Square,
    pinned: chess.Square,
    behind: chess.Square,
) -> bool:
    """True if the same pin existed already, even with the pinning piece further away."""
    old_square = move.from_square if slider == move.to_square else slider
    return (
        pinned in before.attacks(old_square)
        and _pieces_on_ray(before, old_square, pinned) == behind
    )


def exploits_pin(after: chess.Board, square: chess.Square) -> Motif | None:
    """The moved piece sits where a pinned enemy piece would normally take it."""
    piece = after.piece_at(square)
    enemy = after.turn
    for pinned in after.attackers(enemy, square):
        if pinned == after.king(enemy) or not after.is_pinned(enemy, pinned):
            continue
        if square in after.pin(enemy, pinned):
            continue
        cheaper = worth(after.piece_type_at(pinned)) < worth(piece.piece_type)
        # What would they win here if the pinned piece were free to capture?
        unguarded = not after.is_attacked_by(piece.color, square)
        if (cheaper or unguarded) and _is_safe(after, square):
            return Motif("exploits_pin", square, (pinned, after.king(enemy)))
    return None


def removes_defender(before: chess.Board, after: chess.Board, move: chess.Move) -> Motif | None:
    """Captures a piece that was guarding something else."""
    if captured_piece(before, move) is None:
        return None
    mine = before.turn
    guarded = before.attacks(move.to_square) & before.occupied_co[not mine]
    old, new = winnable(before, mine), winnable(after, mine)
    best = None
    for square in guarded:
        if after.piece_type_at(square) in (None, chess.KING, chess.PAWN):
            continue
        gain = new.get(square, 0) - old.get(square, 0)
        if gain > 0 and (best is None or gain > best.gain):
            best = Motif("removes_defender", move.to_square, (square,), gain)
    return best


def traps_piece(before: chess.Board, after: chess.Board, mine: chess.Color) -> Motif | None:
    """An attacked piece has no safe square left."""
    if after.is_check():
        return None
    best = None
    for square, gain in winnable(after, mine).items():
        piece_type = after.piece_type_at(square)
        if piece_type == chess.PAWN or gain < 2:
            continue
        if _has_escape(after, square, gain) or _was_trapped(before, square, mine):
            continue
        if best is None or gain > best.gain:
            best = Motif("traps_piece", _attacker(after, square, mine), (square,), gain)
    return best


def _attacker(board: chess.Board, square: chess.Square, color: chess.Color) -> chess.Square:
    return min(board.attackers(color, square), key=lambda s: worth(board.piece_type_at(s)))


def _has_escape(board: chess.Board, square: chess.Square, at_stake: int) -> bool:
    """True if the piece on `square`, whose turn it is, can get away cheaply."""
    for move in board.legal_moves:
        if move.from_square == square and exchange_value(board, move) > -at_stake + 1:
            return True
    return False


def _was_trapped(before: chess.Board, square: chess.Square, mine: chess.Color) -> bool:
    if before.color_at(square) != (not mine):
        return False
    gain = winnable(before, mine).get(square, 0)
    return gain >= 2 and not _has_escape(with_turn(before, not mine), square, gain)


def threatens_mate(before: chess.Board, after: chess.Board, mine: chess.Color) -> Motif | None:
    """Checkmate comes next move unless the opponent does something about it."""
    if after.is_check():
        return None
    mates = mates_in_one(after, mine)
    if not mates or mates_in_one(before, mine):
        return None
    mate = mates[0]
    return Motif("threatens_mate", mate.from_square, (mate.to_square,), 0, {"mate": mate})
