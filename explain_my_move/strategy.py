"""Finds the quieter ideas in a move: development, structure and king safety.

These are checked against the position before and after the move, so an idea is
only mentioned if the move is what brought it about.
"""

from __future__ import annotations

import chess

from .exchange import VALUE, best_exchange, material, winnable, with_turn
from .points import BAD, Point, join_words, piece_at, side

CENTRE = chess.SquareSet([chess.D4, chess.E4, chess.D5, chess.E5])
MINOR_HOMES = {
    chess.WHITE: {
        chess.B1: chess.KNIGHT,
        chess.G1: chess.KNIGHT,
        chess.C1: chess.BISHOP,
        chess.F1: chess.BISHOP,
    },
    chess.BLACK: {
        chess.B8: chess.KNIGHT,
        chess.G8: chess.KNIGHT,
        chess.C8: chess.BISHOP,
        chess.F8: chess.BISHOP,
    },
}
LONG_DIAGONAL_HOMES = {chess.WHITE: (chess.B2, chess.G2), chess.BLACK: (chess.B7, chess.G7)}


def strengths(before: chess.Board, move: chess.Move) -> list[Point]:
    """Positional points in favour of a move."""
    after = before.copy(stack=False)
    after.push(move)
    checks = (
        _castles,
        _develops,
        _uses_centre,
        _challenges_pawn,
        _rook_file,
        _seventh_rank,
        _outpost,
        _passed_pawn,
        _opens_lines,
        _doubles_up,
        _active_king,
        _makes_escape_square,
        _keeps_piece_out,
    )
    found = [check(before, after, move) for check in checks]
    return [point for point in found if point]


def weaknesses(before: chess.Board, move: chess.Move) -> list[Point]:
    """Positional points against a move."""
    after = before.copy(stack=False)
    after.push(move)
    checks = (
        _gives_up_castling,
        _loosens_king,
        _undevelops,
        _early_queen,
        _moves_twice,
        _bad_pawns,
    )
    found = [check(before, after, move) for check in checks]
    return [point for point in found if point]


# Helpers


def _pawns(board: chess.Board, color: chess.Color) -> chess.SquareSet:
    return board.pieces(chess.PAWN, color)


def _forward(color: chess.Color) -> int:
    return 1 if color == chess.WHITE else -1


def _rank_for(square: chess.Square, color: chess.Color) -> int:
    """Rank counted from `color`'s side of the board, 1 to 8."""
    rank = chess.square_rank(square)
    return rank + 1 if color == chess.WHITE else 8 - rank


def _file_letter(square: chess.Square) -> str:
    return chess.FILE_NAMES[chess.square_file(square)]


def is_endgame(board: chess.Board) -> bool:
    """Few enough pieces left that the king is safe to use."""
    pieces = sum(
        VALUE[p.piece_type] for p in board.piece_map().values() if p.piece_type != chess.PAWN
    )
    return pieces <= (20 if board.queens else 26)


def _undeveloped(board: chess.Board, color: chess.Color) -> list[chess.Square]:
    return [
        square
        for square, piece_type in MINOR_HOMES[color].items()
        if board.piece_at(square) == chess.Piece(piece_type, color)
    ]


def _in_opening(board: chess.Board) -> bool:
    return board.fullmove_number <= 14 and not is_endgame(board)


def is_passed(board: chess.Board, square: chess.Square, color: chess.Color) -> bool:
    """No enemy pawn can block this pawn or capture it on the way to promotion."""
    file, rank = chess.square_file(square), chess.square_rank(square)
    for enemy in _pawns(board, not color):
        if abs(chess.square_file(enemy) - file) <= 1:
            if (chess.square_rank(enemy) - rank) * _forward(color) > 0:
                return False
    return True


# Strengths


def _castles(before, after, move) -> Point | None:
    if not before.is_castling(move):
        return None
    color = before.turn
    short = chess.square_file(move.to_square) > chess.square_file(move.from_square)
    rooks = list(after.pieces(chess.ROOK, color))
    rank = 0 if color == chess.WHITE else 7
    home = [r for r in rooks if chess.square_rank(r) == rank]
    connected = len(home) == 2 and not chess.SquareSet.between(*home) & after.occupied
    extra = " and connects the rooks" if connected else ""
    wing = "kingside" if short else "queenside"
    place = "tucks the king away behind its pawns"
    if not _shelter_files(after, color):
        place = "takes the king out of the middle"
    return Point(
        "castles",
        "Castles",
        f"Castles, which {place} and brings a rook towards the middle.",
        f"Castles {wing}, moving the king to safety{extra}.",
        52,
        squares=(after.king(color),),
    )


def _develops(before, after, move) -> Point | None:
    color = before.turn
    piece = before.piece_at(move.from_square)
    if MINOR_HOMES[color].get(move.from_square) != piece.piece_type or is_endgame(before):
        return None
    if before.is_capture(move):
        return None
    left = len(_undeveloped(after, color))
    name = chess.piece_name(piece.piece_type)
    square = chess.square_name(move.to_square)
    if piece.piece_type == chess.BISHOP and move.to_square in LONG_DIAGONAL_HOMES[color]:
        return Point(
            "fianchetto",
            "Fianchetto",
            f"Puts the bishop on {square}, where it looks down the longest diagonal on the board.",
            f"Fianchettoes the bishop on {square}, controlling the long diagonal.",
            36,
            squares=(move.to_square,),
        )
    tail = " That is the last knight or bishop to come out." if left == 0 else ""
    return Point(
        "develops",
        "Develops a piece",
        f"Brings the {name} off its starting square and into the game.{tail}",
        f"Develops the {name} to {square}.{tail}",
        34,
        squares=(move.to_square,),
    )


def _uses_centre(before, after, move) -> Point | None:
    color = before.turn
    piece_type = before.piece_type_at(move.from_square)
    if move.to_square not in CENTRE:
        if piece_type == chess.KNIGHT and not is_endgame(before):
            reach = after.attacks(move.to_square) & CENTRE
            if len(reach) == 2 and move.from_square in MINOR_HOMES[color]:
                names = join_words([chess.square_name(s) for s in reach])
                return Point(
                    "eyes_centre",
                    "Controls the centre",
                    f"From here the knight controls {names}, two of the four central squares.",
                    f"Controls the central squares {names}.",
                    30,
                    squares=tuple(reach),
                )
        return None
    square = chess.square_name(move.to_square)
    if best_exchange(after, move.to_square) > 0:
        return None
    if piece_type == chess.PAWN:
        if before.is_capture(move):
            return None
        return Point(
            "central_pawn",
            "Takes the centre",
            f"Puts a pawn on {square}, in the middle of the board. Pieces have more room "
            "when you control the centre.",
            f"Occupies the centre with a pawn on {square}, gaining space.",
            38 if _in_opening(before) else 26,
            squares=(move.to_square,),
        )
    if piece_type == chess.KNIGHT and not before.is_capture(move):
        moves = len(after.attacks(move.to_square))
        return Point(
            "central_piece",
            "Centralises",
            f"Places the knight in the centre, where it reaches {moves} squares.",
            f"Centralises the knight on {square}, where it covers {moves} squares.",
            33,
            squares=(move.to_square,),
        )
    return None


def _challenges_pawn(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) != chess.PAWN or before.is_capture(move):
        return None
    targets = after.attacks(move.to_square) & _pawns(after, not color) & CENTRE
    if targets:
        target = next(iter(targets))
        return Point(
            "challenges_centre",
            "Challenges the centre",
            f"Attacks the central {piece_at(after, target)} with a pawn, to break up "
            f"{side(not color)}'s hold on the middle.",
            f"Challenges the {piece_at(after, target)} and fights for the centre.",
            37,
            squares=(target,),
            arrows=((move.to_square, target),),
        )
    covered = after.attacks(move.to_square) & CENTRE
    if covered and _in_opening(before) and move.from_square in _pawn_homes(color, "cf"):
        square = chess.square_name(next(iter(covered)))
        return Point(
            "side_pawn_centre",
            "Fights for the centre",
            f"Uses a side pawn to control {square} in the centre.",
            f"Controls {square} from the flank, keeping the central pawns flexible.",
            29,
            squares=tuple(covered),
        )
    return None


def _pawn_homes(color: chess.Color, files: str) -> set[chess.Square]:
    rank = 1 if color == chess.WHITE else 6
    return {chess.square(chess.FILE_NAMES.index(f), rank) for f in files}


def _rook_file(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) != chess.ROOK:
        return None
    if chess.square_file(move.from_square) == chess.square_file(move.to_square):
        return None
    file = chess.BB_FILES[chess.square_file(move.to_square)]
    old_file = chess.BB_FILES[chess.square_file(move.from_square)]
    if _pawns(after, color) & file:
        return None
    was_open = not _pawns(before, color) & old_file
    enemy = _pawns(after, not color) & file
    letter = _file_letter(move.to_square)
    if not enemy:
        if was_open and not _pawns(before, not color) & old_file:
            return None
        return Point(
            "open_file",
            "Takes the open file",
            f"Puts the rook on the {letter}-file, which has no pawns in the way, so it can "
            "reach deep into the board.",
            f"Takes the open {letter}-file with the rook.",
            35,
            squares=(move.to_square,),
        )
    if was_open:
        return None
    return Point(
        "half_open_file",
        "Uses the half-open file",
        f"Lines the rook up on the {letter}-file, where only {side(not color)} has a pawn.",
        f"Places the rook on the half-open {letter}-file to pressure the "
        f"{piece_at(after, next(iter(enemy)))}.",
        29,
        squares=(move.to_square,),
    )


def _seventh_rank(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) != chess.ROOK:
        return None
    if _rank_for(move.to_square, color) != 7 or _rank_for(move.from_square, color) == 7:
        return None
    if best_exchange(after, move.to_square) > 0:
        return None
    rank = chess.BB_RANKS[chess.square_rank(move.to_square)]
    pawns = _pawns(after, not color) & rank
    king_cut = _rank_for(after.king(not color), color) == 8
    if not pawns and not king_cut:
        return None
    reason = "attack pawns from behind" if pawns else "trap the king on the edge"
    if pawns and king_cut:
        reason = "attack the pawns and trap the king on the edge"
    return Point(
        "seventh_rank",
        "Rook on the seventh",
        f"Gets the rook to {side(not color)}'s second row, where it can {reason}.",
        f"The rook reaches the seventh rank, ready to {reason}.",
        40,
        squares=(move.to_square,),
    )


def _outpost(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) not in (chess.KNIGHT, chess.BISHOP):
        return None
    if _rank_for(move.to_square, color) not in (4, 5, 6) or (
        _in_opening(before) and (_rank_for(move.to_square, color) == 4)
    ):
        return None
    if not after.attackers(color, move.to_square) & _pawns(after, color):
        return None
    if best_exchange(after, move.to_square) > 0:
        return None
    file, rank = chess.square_file(move.to_square), chess.square_rank(move.to_square)
    for enemy in _pawns(after, not color):
        beside = abs(chess.square_file(enemy) - file) == 1
        if beside and (chess.square_rank(enemy) - rank) * _forward(color) > 0:
            return None  # a pawn can still come and chase it away
    name = chess.piece_name(before.piece_type_at(move.from_square))
    square = chess.square_name(move.to_square)
    return Point(
        "outpost",
        "Outpost",
        f"On {square} the {name} is guarded by a pawn, and no enemy pawn can ever chase it away.",
        f"Establishes an outpost on {square}: protected by a pawn and out of reach of enemy pawns.",
        44,
        squares=(move.to_square,),
    )


def _passed_pawn(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) != chess.PAWN or move.promotion:
        return None
    if not is_passed(after, move.to_square, color) or best_exchange(after, move.to_square) > 0:
        return None
    rank = _rank_for(move.to_square, color)
    if rank < 4:
        return None
    square = chess.square_name(move.to_square)
    steps = 8 - rank
    if is_passed(before, move.from_square, color) and not before.is_capture(move):
        away = "one step" if steps == 1 else f"{steps} steps"
        return Point(
            "pushes_passed_pawn",
            "Pushes a passed pawn",
            f"Moves the pawn to {square}, {away} from becoming a queen, with no enemy pawn "
            "able to stop it.",
            f"Advances the passed pawn to {square}, {away} from promotion.",
            30 + 4 * max(0, rank - 4),
            squares=(move.to_square,),
        )
    return Point(
        "creates_passed_pawn",
        "Creates a passed pawn",
        f"Creates a passed pawn on {square}: no enemy pawn can block it or capture it on the "
        "way to becoming a queen.",
        f"Creates a passed pawn on {square}.",
        41,
        squares=(move.to_square,),
    )


def _opens_lines(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) != chess.PAWN or not _in_opening(before):
        return None
    opened = []
    for square in after.pieces(chess.BISHOP, color):
        gained = len(after.attacks(square)) - len(before.attacks(square))
        if gained >= 3 and not before.attacks(square) & ~before.occupied:
            opened.append(square)
    if not opened:
        return None
    return Point(
        "opens_bishop",
        "Frees the bishop",
        f"Opens a path for the {piece_at(after, opened[0])}, which was stuck behind its pawns.",
        f"Opens the diagonal of the {piece_at(after, opened[0])}.",
        28,
        squares=tuple(opened),
    )


def _doubles_up(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) not in (chess.ROOK, chess.QUEEN):
        return None
    file = chess.BB_FILES[chess.square_file(move.to_square)]
    if chess.square_file(move.from_square) == chess.square_file(move.to_square):
        return None
    if _pawns(after, color) & file:
        return None
    heavy = after.pieces(chess.ROOK, color) | after.pieces(chess.QUEEN, color)
    for partner in (heavy & file) - chess.SquareSet([move.to_square]):
        if not chess.SquareSet.between(partner, move.to_square) & after.occupied:
            letter = _file_letter(move.to_square)
            return Point(
                "battery",
                "Doubles on the file",
                f"Lines up two powerful pieces on the {letter}-file, so each backs up the other.",
                f"Doubles the heavy pieces on the {letter}-file.",
                36,
                squares=(move.to_square, partner),
            )
    return None


def _active_king(before, after, move) -> Point | None:
    if before.piece_type_at(move.from_square) != chess.KING or not is_endgame(before):
        return None
    if before.is_check() or before.is_castling(move):
        return None
    old = min(chess.square_distance(move.from_square, s) for s in CENTRE)
    new = min(chess.square_distance(move.to_square, s) for s in CENTRE)
    if new >= old:
        return None
    return Point(
        "active_king",
        "Activates the king",
        "Brings the king towards the centre. With few pieces left it is safe there and becomes "
        "a strong fighting piece.",
        "Centralises the king, which is an active piece in the endgame.",
        32,
        squares=(move.to_square,),
    )


def _makes_escape_square(before, after, move) -> Point | None:
    color = before.turn
    king = before.king(color)
    if before.piece_type_at(move.from_square) != chess.PAWN or _rank_for(king, color) != 1:
        return None
    if chess.square_distance(king, move.from_square) > 1:
        return None
    enemy_heavy = after.pieces(chess.ROOK, not color) | after.pieces(chess.QUEEN, not color)
    if not enemy_heavy or before.fullmove_number < 12:
        return None
    second = chess.BB_RANKS[1 if color == chess.WHITE else 6]
    ahead = before.attacks(king) & second
    if any(before.color_at(s) != color for s in ahead):
        return None
    square = chess.square_name(move.from_square)
    return Point(
        "escape_square",
        "Gives the king air",
        f"Gives the king an escape square on {square}, so it cannot be trapped on the back row.",
        f"Makes luft on {square}, removing any back-rank mate.",
        31,
        squares=(move.from_square,),
    )


def _keeps_piece_out(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) != chess.PAWN:
        return None
    if chess.square_file(move.to_square) not in (0, 7) or before.is_capture(move):
        return None
    view = with_turn(before, not color)
    for square in after.attacks(move.to_square):
        if after.piece_at(square):
            continue
        for visitor in view.attackers(not color, square):
            kind = view.piece_type_at(visitor)
            if kind in (chess.BISHOP, chess.KNIGHT):
                name = chess.piece_name(kind)
                return Point(
                    "keeps_piece_out",
                    "Takes away a square",
                    f"Stops {side(not color)}'s {name} from coming to {chess.square_name(square)}.",
                    f"Takes {chess.square_name(square)} away from the {piece_at(before, visitor)}.",
                    27,
                    squares=(square,),
                    arrows=((move.to_square, square),),
                )
    return None


# Weaknesses


def _gives_up_castling(before, after, move) -> Point | None:
    color = before.turn
    if before.is_castling(move) or not before.has_castling_rights(color):
        return None
    if after.has_castling_rights(color) or before.piece_type_at(move.from_square) != chess.KING:
        return None
    if is_endgame(before):
        return None
    return Point(
        "loses_castling",
        "Loses castling",
        "Moving the king means it can no longer castle, so it will be harder to keep safe.",
        "Gives up the right to castle, leaving the king in the centre.",
        40,
        BAD,
        squares=(move.to_square,),
    )


def _loosens_king(before, after, move) -> Point | None:
    color = before.turn
    king = before.king(color)
    if before.piece_type_at(move.from_square) != chess.PAWN or is_endgame(before):
        return None
    if chess.square_file(king) not in (0, 1, 2, 6, 7) or _rank_for(king, color) > 2:
        return None
    if chess.square_distance(king, move.from_square) > 1:
        return None
    if not after.pieces(chess.QUEEN, not color):
        return None
    return Point(
        "loosens_king",
        "Weakens the king",
        "Moves a pawn that was sheltering the king, which opens it up to attack.",
        f"Loosens the pawn cover around the {piece_at(after, after.king(color))}.",
        34,
        BAD,
        squares=(move.from_square,),
    )


def _undevelops(before, after, move) -> Point | None:
    color = before.turn
    piece_type = before.piece_type_at(move.from_square)
    if piece_type not in (chess.KNIGHT, chess.BISHOP) or not _in_opening(before):
        return None
    if _rank_for(move.to_square, color) != 1 or _rank_for(move.from_square, color) == 1:
        return None
    name = chess.piece_name(piece_type)
    return Point(
        "undevelops",
        "Moves backwards",
        f"Puts the {name} back on the first row, where it does very little.",
        f"Retreats the {name} to the back rank and loses time.",
        33,
        BAD,
        squares=(move.to_square,),
    )


def _early_queen(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) != chess.QUEEN or before.fullmove_number > 8:
        return None
    if len(_undeveloped(before, color)) < 3 or before.is_capture(move):
        return None
    return Point(
        "early_queen",
        "Early queen",
        "Brings the queen out before the knights and bishops, so it can be chased around.",
        "Develops the queen too early, where it can be attacked with gain of time.",
        36,
        BAD,
        squares=(move.to_square,),
    )


def _moves_twice(before, after, move) -> Point | None:
    color = before.turn
    piece_type = before.piece_type_at(move.from_square)
    if piece_type not in (chess.KNIGHT, chess.BISHOP) or before.fullmove_number > 10:
        return None
    if before.is_capture(move) or move.from_square in MINOR_HOMES[color]:
        return None
    if winnable(before, not color).get(move.from_square):
        return None  # it had to move
    waiting = _undeveloped(before, color)
    if len(waiting) < 2:
        return None
    name = chess.piece_name(piece_type)
    return Point(
        "moves_twice",
        "Same piece twice",
        f"Moves the {name} a second time while {len(waiting)} other knights and bishops have "
        "not moved at all.",
        f"Spends another move on the {name} with {len(waiting)} minor pieces still undeveloped.",
        30,
        BAD,
        squares=tuple(waiting),
    )


def _bad_pawns(before, after, move) -> Point | None:
    color = before.turn
    if before.piece_type_at(move.from_square) != chess.PAWN:
        return None
    if not before.is_capture(move):
        return None
    file = chess.square_file(move.to_square)
    same_file = _pawns(after, color) & chess.BB_FILES[file]
    if len(same_file) < 2:
        return None
    letter = chess.FILE_NAMES[file]
    return Point(
        "doubles_pawns",
        "Doubled pawns",
        f"Leaves two pawns on the {letter}-file, where they block each other.",
        f"Accepts doubled pawns on the {letter}-file.",
        24,
        BAD,
        squares=tuple(same_file),
    )


# What a line does to one side


def damage(board: chess.Board, line, victim: chess.Color, limit: int = 8) -> list[Point]:
    """Lasting harm `victim` suffers over an engine line, material aside.

    Many bad moves lose no material. They let the king be dragged into the open
    or the pawns be broken up. This plays the line out and reports what is still
    true at the end of it.
    """
    view = board.copy(stack=False)
    other = not victim
    doubled_at_start = _doubled_files(view, victim)
    could_castle = view.has_castling_rights(victim) and not is_endgame(view)
    king_event = None
    pawn_event = None
    for move in line[:limit]:
        if not view.is_legal(move):
            break
        san = view.san(move)
        if view.turn == victim and king_event is None and not is_endgame(view):
            if view.piece_type_at(move.from_square) == chess.KING and not view.is_castling(move):
                exposed = _rank_for(move.to_square, victim) >= 2 and view.pieces(chess.QUEEN, other)
                if could_castle or (exposed and _rank_for(move.to_square, victim) >= 3):
                    king_event = (san, could_castle)
        view.push(move)
        if pawn_event is None and _doubled_files(view, victim) - doubled_at_start:
            pawn_event = san
    points = []
    name = side(victim)
    king = view.king(victim)
    if king_event and not is_endgame(view):
        san, lost_castling = king_event
        if lost_castling:
            points.append(
                Point(
                    "king_stuck",
                    "King loses castling",
                    f"{name}'s king is forced to move ({san}), so it can never castle to safety.",
                    f"{name} has to play {san} and loses the right to castle.",
                    46,
                    squares=(king,),
                )
            )
        else:
            points.append(
                Point(
                    "king_exposed",
                    "King dragged out",
                    f"{name}'s king is pulled out from behind its pawns ({san}) and is in danger.",
                    f"{name}'s king is drawn into the open with {san}.",
                    48,
                    squares=(king,),
                )
            )
    broken = _doubled_files(view, victim) - doubled_at_start
    if pawn_event and broken:
        file = min(broken)
        letter = chess.FILE_NAMES[file]
        near_king = file in _shelter_files(view, victim) and not is_endgame(view)
        where = " right in front of the king" if near_king else ""
        points.append(
            Point(
                "pawns_broken",
                "Damaged pawns",
                f"{name} is left with two pawns stuck on the {letter}-file{where} ({pawn_event}).",
                f"{name}'s pawns are doubled on the {letter}-file after {pawn_event}{where}.",
                44 if near_king else 35,
                squares=tuple(_pawns(view, victim) & chess.BB_FILES[file]),
            )
        )
    for pawn in _pawns(view, other):
        if _rank_for(pawn, other) >= 5 and is_passed(view, pawn, other):
            if not (board.piece_at(pawn) == view.piece_at(pawn) and is_passed(board, pawn, other)):
                points.append(
                    Point(
                        "passed_pawn_runs",
                        "Dangerous passed pawn",
                        f"{side(other)} gets a passed pawn on {chess.square_name(pawn)}, which no "
                        "enemy pawn can stop.",
                        f"{side(other)} obtains a passed pawn on {chess.square_name(pawn)}.",
                        40,
                        squares=(pawn,),
                    )
                )
                break
    return points


def _shelter_files(board: chess.Board, color: chess.Color) -> set[int]:
    """Files where a pawn stands at most two ranks in front of the king, or next to that."""
    king = board.king(color)
    files = set()
    for pawn in _pawns(board, color):
        ahead = (chess.square_rank(pawn) - chess.square_rank(king)) * _forward(color)
        if abs(chess.square_file(pawn) - chess.square_file(king)) <= 1 and 1 <= ahead <= 2:
            files.add(chess.square_file(pawn))
    return files


def _doubled_files(board: chess.Board, color: chess.Color) -> set[int]:
    pawns = _pawns(board, color)
    return {f for f in range(8) if len(pawns & chess.BB_FILES[f]) > 1}


def activity(board: chess.Board, color: chess.Color) -> int:
    """How many squares the pieces of one side can reach."""
    own = board.occupied_co[color]
    pieces = own & ~board.pawns & ~board.kings
    return sum(len(board.attacks(s) & ~own) for s in chess.SquareSet(pieces))


def is_ahead(board: chess.Board, color: chess.Color) -> bool:
    return material(board, color) >= 3
