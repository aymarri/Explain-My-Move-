"""Counts what captures are really worth.

"Attacked and undefended" is not enough to say a piece is lost. A defended
queen attacked by a pawn is lost, and an undefended pawn is safe if taking it
is illegal because of a pin. The functions here play out the captures on a
square, cheapest piece first, using only legal moves, and report the result in
pawns (pawn 1, knight 3, bishop 3, rook 5, queen 9).
"""

from __future__ import annotations

import chess

VALUE = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}
KING_WORTH = 100  # used when comparing pieces, never when counting material


def worth(piece_type: chess.PieceType) -> int:
    """Piece value for comparisons, where losing the king is the worst outcome."""
    return KING_WORTH if piece_type == chess.KING else VALUE[piece_type]


def material(board: chess.Board, color: chess.Color) -> int:
    """Material lead of `color` over the other side, in pawns."""
    total = 0
    for piece_type in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        lead = len(board.pieces(piece_type, color)) - len(board.pieces(piece_type, not color))
        total += VALUE[piece_type] * lead
    return total


def captured_piece(board: chess.Board, move: chess.Move) -> chess.PieceType | None:
    if board.is_en_passant(move):
        return chess.PAWN
    if board.is_castling(move):
        return None
    return board.piece_type_at(move.to_square)


def best_exchange(board: chess.Board, square: chess.Square) -> int:
    """Most the side to move can win by starting to capture on `square`."""
    captures = list(board.generate_legal_captures(to_mask=chess.BB_SQUARES[square]))
    if not captures:
        return 0
    cheapest = min(captures, key=lambda m: worth(board.piece_type_at(m.from_square)))
    return max(0, exchange_value(board, cheapest))


def exchange_value(board: chess.Board, move: chess.Move) -> int:
    """Material won or lost by `move` once captures on its target square end."""
    taken = captured_piece(board, move)
    gain = VALUE[taken] if taken else 0
    if move.promotion:
        gain += VALUE[move.promotion] - VALUE[chess.PAWN]
    board.push(move)
    try:
        return gain - best_exchange(board, move.to_square)
    finally:
        board.pop()


def with_turn(board: chess.Board, color: chess.Color) -> chess.Board:
    """The same position with `color` to move, for asking what they threaten."""
    if board.turn == color:
        return board
    other = board.copy(stack=False)
    other.turn = color
    other.ep_square = None
    return other


def winnable(board: chess.Board, by: chess.Color) -> dict[chess.Square, int]:
    """Enemy pieces `by` could win material on if it were their turn."""
    view = with_turn(board, by)
    result = {}
    for square in chess.SquareSet(view.occupied_co[not by] & ~view.kings):
        if view.is_attacked_by(by, square):
            gain = best_exchange(view, square)
            if gain > 0:
                result[square] = gain
    return result


def forced_gain(board: chess.Board, color: chess.Color) -> int:
    """Least material `color` wins next move, whatever the opponent replies.

    The opponent is to move in `board`. Every legal reply is tried, and anything
    the reply itself captures is subtracted. Zero means there is a defence.
    """
    replies = sorted(board.legal_moves, key=lambda m: not board.is_capture(m))
    least = None
    view = board.copy(stack=False)
    for reply in replies:
        taken = captured_piece(view, reply)
        lost = VALUE[taken] if taken else 0
        if reply.promotion:
            lost += VALUE[reply.promotion] - VALUE[chess.PAWN]
        view.push(reply)
        if view.is_checkmate():
            return 0
        gain = max(winnable(view, color).values(), default=0) - lost
        view.pop()
        if least is None or gain < least:
            least = gain
            if least <= 0:
                return 0
    return least or 0


def mates_in_one(board: chess.Board, by: chess.Color) -> list[chess.Move]:
    """Moves that would give checkmate at once if it were `by`'s turn."""
    view = with_turn(board, by)
    if view.is_check() and view is not board:
        return []
    return [m for m in view.legal_moves if view.gives_check(m) and _is_mate(view, m)]


def _is_mate(board: chess.Board, move: chess.Move) -> bool:
    board.push(move)
    try:
        return board.is_checkmate()
    finally:
        board.pop()


def settled_material(
    board: chess.Board, line: list[chess.Move], color: chess.Color, limit: int = 10
) -> tuple[int, int]:
    """Follows a line and reports what it wins or loses once things calm down.

    Returns the material `color` gained (negative for a loss) and how many moves
    of the line it took. A position counts as calm when nobody is in check and
    neither side can win anything by capturing. The first calm point that agrees
    with where the line ends up is used, so a brief lead that is taken straight
    back is not reported as a win.
    """
    view = board.copy(stack=False)
    start = material(view, color)
    calm: list[tuple[int, int]] = []
    played = 0
    for move in line[:limit]:
        if not view.is_legal(move):
            break
        view.push(move)
        played += 1
        if view.is_checkmate():
            calm.append((material(view, color) - start, played))
            break
        if not (view.is_check() or winnable(view, view.turn) or winnable(view, not view.turn)):
            calm.append((material(view, color) - start, played))
    if not calm:
        return material(view, color) - start, played
    final = calm[-1][0]
    for change, moves in calm:
        if change == final or change * final > 0:
            return change, moves
    return calm[-1]
