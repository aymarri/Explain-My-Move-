"""Reviews whole games: grades every move, explains it and sums up the result."""

from __future__ import annotations

import io
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from types import SimpleNamespace

import chess
import chess.pgn

from .clock import think_times
from .exchange import VALUE, captured_piece, settled_material, winnable
from .explain import Explanation, Line, explain, san_line
from .openings import in_book, opening_name
from .points import side
from .scoring import (
    MISTAKE_LOSS,
    PROMISING,
    Grade,
    Score,
    grade_by_loss,
    is_miss,
    mean_accuracy,
    move_accuracy,
    win_loss,
)
from .tactics import find_motifs

PHASES = ("Opening", "Middlegame", "Endgame")


class BadGame(ValueError):
    """The text could not be read as a chess game or position."""


@dataclass
class MoveReview:
    """One reviewed move and everything the interface shows about it."""

    ply: int
    number: int
    color: chess.Color
    san: str
    uci: str
    fen_before: str
    fen_after: str
    grade: Grade
    score: Score
    best_score: Score
    loss: float
    accuracy: float
    best_uci: str | None
    explanation: Explanation
    phase: str = PHASES[0]
    opening: tuple[str, str] | None = None
    clock: dict | None = None

    def to_dict(self) -> dict:
        return {
            "ply": self.ply,
            "number": self.number,
            "color": side(self.color).lower(),
            "san": self.san,
            "uci": self.uci,
            "fen_before": self.fen_before,
            "fen_after": self.fen_after,
            "grade": self.grade.value,
            "symbol": self.grade.symbol,
            "bad": self.grade.is_bad,
            "score": self.score.to_dict(),
            "best_score": self.best_score.to_dict(),
            "loss": round(self.loss, 1),
            "accuracy": round(self.accuracy, 1),
            "best_uci": self.best_uci,
            "phase": self.phase,
            "opening": list(self.opening) if self.opening else None,
            "clock": self.clock,
            "explanation": self.explanation.to_dict(),
        }


@dataclass
class GameReview:
    headers: dict[str, str]
    start_fen: str
    moves: list[MoveReview] = field(default_factory=list)

    def summary(self) -> dict:
        return summarise(self)

    def to_dict(self) -> dict:
        return {
            "headers": self.headers,
            "start_fen": self.start_fen,
            "moves": [m.to_dict() for m in self.moves],
            "summary": self.summary(),
        }


def read_game(text: str) -> chess.pgn.Game:
    """Reads one game from PGN text, with an error message a person can use."""
    if not text.strip():
        raise BadGame("Paste a game first.")
    game = chess.pgn.read_game(io.StringIO(text.strip()))
    if game is None or not game.variations:
        raise BadGame("No moves were found. Paste the full PGN of a game.")
    if game.errors:
        raise BadGame(f"The game could not be read past this point: {game.errors[0]}")
    if not all(game.mainline_moves()):
        raise BadGame("The game skips a move (written as --), so it cannot be reviewed.")
    board = game.board()
    if board.uci_variant != "chess" or board.chess960:
        raise BadGame("Only standard chess is supported, not variants.")
    if not board.is_valid():
        raise BadGame("The game starts from a position that is not legal.")
    return game


def read_position(fen: str) -> chess.Board:
    """Reads a FEN. Empty text means the starting position."""
    try:
        board = chess.Board(fen.strip()) if fen.strip() else chess.Board()
    except ValueError as error:
        raise BadGame("That is not a valid FEN.") from error
    problem = position_problem(board)
    if problem:
        raise BadGame(problem)
    return board


def position_problem(board: chess.Board) -> str | None:
    """Says in one sentence why a position cannot be used, or None if it can."""
    status = board.status()
    if status == chess.STATUS_VALID:
        return None
    waiting = side(not board.turn)
    for flag, words in (
        (chess.STATUS_MISSING_KING, "Each side needs a king."),
        (chess.STATUS_TOO_MANY_KINGS, "Each side can have only one king."),
        (chess.STATUS_PAWNS_ON_BACKRANK, "A pawn cannot stand on the first or last row."),
        (
            chess.STATUS_TOO_MUCH_MATERIAL,
            "One side has more pieces than a game can have, counting the pawns it has left.",
        ),
        (
            chess.STATUS_OPPOSITE_CHECK,
            f"{waiting} is in check, but it is not {waiting}'s turn to move.",
        ),
        (
            chess.STATUS_INVALID_CASTLING_RIGHTS,
            "Castling needs the king and that rook on the squares they started on.",
        ),
        (chess.STATUS_INVALID_EP_SQUARE, "The en passant square does not fit the position."),
    ):
        if status & flag:
            return words
    return "That position cannot happen in a game of chess."


def judge_move(
    before: chess.Board,
    move: chess.Move,
    best_lines: list[Line],
    after_lines: list[Line],
    earlier: Score | None = None,
) -> MoveReview:
    """Grades and explains one move from the engine's view before and after it.

    `earlier` is the score before the opponent's last move, if there was one. It
    tells a missed chance from a plain mistake.
    """
    mover = before.turn
    after = before.copy()
    after.push(move)
    best, played = best_lines[0], after_lines[0]
    best_move = best.moves[0] if best.moves else None
    if best_move == move:
        # Same move, so any difference is only the engine seeing one move further.
        loss, accuracy = 0.0, 100.0
        grade = Grade.BEST
    else:
        loss = win_loss(best.score, played.score, mover)
        accuracy = move_accuracy(best.score, played.score, mover)
        grade = grade_by_loss(best.score, played.score, mover)
        if is_miss(grade, best.score, played.score, mover, earlier):
            grade = Grade.MISS
    grade = _refine(grade, before, after, move, best_lines, after_lines, loss)
    return MoveReview(
        ply=len(before.move_stack) + 1,
        number=before.fullmove_number,
        color=mover,
        san=before.san(move),
        uci=move.uci(),
        fen_before=before.fen(),
        fen_after=after.fen(),
        grade=grade,
        score=played.score,
        best_score=best.score,
        loss=loss,
        accuracy=accuracy,
        best_uci=best_move.uci() if best_move else None,
        explanation=explain(before, move, grade, best, played),
        opening=opening_name(after),
    )


def _refine(
    grade: Grade,
    before: chess.Board,
    after: chess.Board,
    move: chess.Move,
    best_lines: list[Line],
    after_lines: list[Line],
    loss: float,
) -> Grade:
    """Adds the grades that depend on more than the score."""
    if before.legal_moves.count() == 1:
        return Grade.FORCED
    if after.is_checkmate():
        return Grade.BEST  # some short mates are in the opening list too
    if loss < MISTAKE_LOSS and in_book(after):
        return Grade.THEORY
    if grade in (Grade.GOOD, Grade.INACCURACY) and _is_tricky(after, best_lines[0], after_lines):
        return Grade.TRICKY
    if grade not in (Grade.BEST, Grade.EXCELLENT):
        return grade
    if _is_brilliant(before, after, move, best_lines, after_lines[0]):
        return Grade.BRILLIANT
    if grade is Grade.BEST and _is_only_move(before, move, best_lines):
        return Grade.GREAT
    return grade


def _is_brilliant(
    before: chess.Board,
    after: chess.Board,
    move: chess.Move,
    best_lines: list[Line],
    played: Line,
) -> bool:
    """A sound sacrifice: gives up a piece on purpose and it works."""
    mover = before.turn
    if after.is_checkmate() or before.is_check():
        return False
    if played.score.win_chance(mover) < 50:
        return False
    if len(best_lines) > 1 and best_lines[1].score.win_chance(mover) > 95:
        return False  # already winning without it
    taken = captured_piece(before, move)
    offered = max(winnable(after, not mover).values(), default=0)
    already = max(winnable(before, not mover).values(), default=0)
    if offered - (VALUE[taken] if taken else 0) < 2 or offered <= already:
        return False
    # The offer has to be real: the material must not come straight back.
    if not played.moves or not after.is_capture(played.moves[0]):
        return True
    change, steps = settled_material(before, [move, *played.moves], mover)
    return change < 0 or steps >= 5 or played.score.mate_for(mover) is not None


def _is_tricky(after: chess.Board, best: Line, replies: list[Line]) -> bool:
    """Not the best move, but only one reply holds, and it is not an obvious one.

    Any other reply has to leave the mover better, and at least as well off
    as the best move would have.
    """
    if len(replies) < 2 or after.legal_moves.count() < 3:
        return False
    mover = not after.turn
    otherwise = replies[1].score.win_chance(mover)
    if otherwise < max(PROMISING, best.score.win_chance(mover)):
        return False
    return _is_only_move(after, replies[0].moves[0], replies)


def _is_only_move(before: chess.Board, move: chess.Move, best_lines: list[Line]) -> bool:
    """Every other move is much worse, and this one was not obvious."""
    if len(best_lines) < 2:
        return False
    mover = before.turn
    gap = best_lines[0].score.win_chance(mover) - best_lines[1].score.win_chance(mover)
    if gap < MISTAKE_LOSS:
        return False
    for motif in find_motifs(before, move):
        if motif.kind in ("wins_material", "trade"):
            return False  # taking a free piece or taking back is not a great find
        if motif.kind == "checkmate":
            return False
    return True


def review_game(
    game: chess.pgn.Game,
    analyse_all: Callable[[list[chess.Board]], Iterator[list[Line]]],
) -> Iterator[MoveReview]:
    """Reviews a game move by move, yielding each result as soon as it is ready.

    Every position is searched once and used twice, as "after" for one move and
    "before" for the next. That halves the work and keeps the two scores
    consistent with each other.
    """
    boards = [game.board()]
    moves = list(game.mainline_moves())
    for move in moves:
        after = boards[-1].copy()
        after.push(move)
        boards.append(after)

    results = analyse_all(boards)
    lines = next(results)
    earlier = None
    phase = PHASES[0]
    for board, move, clock in zip(boards, moves, think_times(game)):
        next_lines = next(results)
        review = judge_move(board, move, lines, next_lines, earlier)
        phase = review.phase = game_phase(board, phase)
        review.clock = clock
        yield review
        earlier, lines = lines[0].score, next_lines


def game_phase(board: chess.Board, current: str = PHASES[0]) -> str:
    """Opening, middlegame or endgame, judged by the pieces and not the move number.

    A phase never goes backwards, so `current` is the phase of the move before.
    """
    pieces = chess.popcount(board.occupied & ~board.pawns & ~board.kings)
    if current == PHASES[2] or pieces <= 6:
        return PHASES[2]
    home = min(
        chess.popcount(board.occupied_co[chess.WHITE] & chess.BB_RANK_1),
        chess.popcount(board.occupied_co[chess.BLACK] & chess.BB_RANK_8),
    )
    if current == PHASES[1] or pieces <= 10 or home <= 4:
        return PHASES[1]
    return PHASES[0]


def summarise(review: GameReview) -> dict:
    """Accuracy, grade counts, phases, key moments and the lesson of the game."""
    moves = review.moves
    if not moves:
        return {}
    named = [m.opening for m in moves if m.opening]
    left_book = next((m for m in moves if m.grade is not Grade.THEORY), None)
    players = _players(moves)
    for color in (chess.WHITE, chess.BLACK):
        players[side(color).lower()]["themes"] = dict(
            Counter(
                m.explanation.theme for m in moves if m.color == color and m.grade.is_bad
            ).most_common()
        )
    return {
        "white": players["white"],
        "black": players["black"],
        "opening": list(named[-1]) if named else None,
        "left_book_ply": left_book.ply if left_book and named else None,
        "key_plies": [m.ply for m in key_moments(moves)],
        "story": tell_story(review),
    }


def _players(moves: list[MoveReview]) -> dict[str, dict]:
    """Accuracy and grade counts of each side."""
    players = {}
    for color in (chess.WHITE, chess.BLACK):
        own = [m for m in moves if m.color == color]
        phases = {p: mean_accuracy(m.accuracy for m in own if m.phase == p) for p in PHASES}
        players[side(color).lower()] = {
            "accuracy": mean_accuracy(m.accuracy for m in own),
            "moves": len(own),
            "grades": dict(Counter(m.grade.value for m in own)),
            "phases": {phase: value for phase, value in phases.items() if value is not None},
        }
    return players


def rescore(saved: dict) -> dict:
    """Brings a review saved by an older version up to today's marks and accuracy.

    Everything needed is in the saved scores, so the engine is not used again. What
    depends on more than the scores, such as a brilliant move, stays as it was.
    """
    moves, earlier = [], None
    for move in saved["moves"]:
        mover = move["color"] == "white"
        before, after = Score.from_dict(move["best_score"]), Score.from_dict(move["score"])
        grade = Grade("Theory" if move["grade"] == "Book" else move["grade"])
        if grade.is_bad:
            grade = grade_by_loss(before, after, mover)
            if is_miss(grade, before, after, mover, earlier):
                grade = Grade.MISS
        best = move["uci"] == move["best_uci"]
        accuracy = 100.0 if best else move_accuracy(before, after, mover)
        move.update(
            grade=grade.value,
            symbol=grade.symbol,
            bad=grade.is_bad,
            accuracy=round(accuracy, 1),
        )
        moves.append(
            SimpleNamespace(color=mover, phase=move["phase"], grade=grade, accuracy=accuracy)
        )
        earlier = before
    if moves:
        for name, player in _players(moves).items():
            saved["summary"][name].update(player)
    return saved


def key_moments(moves: list[MoveReview], limit: int = 5) -> list[MoveReview]:
    """The few moves that changed the game most, in the order they were played."""
    swings = [m for m in moves if m.grade.is_bad or m.grade in (Grade.BRILLIANT, Grade.GREAT)]
    swings.sort(key=lambda m: m.loss if m.grade.is_bad else 12, reverse=True)
    return sorted(swings[:limit], key=lambda m: m.ply)


def tell_story(review: GameReview) -> str:
    """One or two sentences on what decided the game."""
    moves = review.moves
    winner = _winner(review)
    worst = max(moves, key=lambda m: m.loss)
    # Losing a forced mate can be a blunder without costing much winning chance.
    serious = any(m.grade.is_serious for m in moves)
    if worst.loss < MISTAKE_LOSS and not serious:
        return "A clean game. Neither side made a serious mistake."
    if winner is None:
        return f"The biggest swing was {_name(worst)}. {_first_text(worst)}"

    loser = not winner
    if moves[-1].score.win_chance(loser) >= 50 and moves[-1].score.winner is None:
        return (
            f"{side(loser)} was not losing on the board when the game ended, so it was probably "
            f"decided by time or a resignation. The biggest swing was {_name(worst)}. "
            f"{_first_text(worst)}"
        )
    decisive = _turning_point(moves, loser)
    if decisive is None:
        slip = max((m for m in moves if m.color == loser), key=lambda m: m.loss)
        return (
            f"{side(winner)} was better for most of the game. {side(loser)}'s costliest move was "
            f"{_name(slip)}. {_first_text(slip)}"
        )
    return f"The game turned on {_name(decisive)}. {_first_text(decisive)}"


def _name(move: MoveReview) -> str:
    return f"{move.number}{'.' if move.color else '...'}{move.san}"


def _first_text(move: MoveReview) -> str:
    points = move.explanation.points
    return points[0].beginner if points else ""


def _winner(review: GameReview) -> chess.Color | None:
    result = review.headers.get("Result", "*")
    if result in ("1-0", "0-1"):
        return result == "1-0"
    return review.moves[-1].score.winner


def _turning_point(moves: list[MoveReview], loser: chess.Color) -> MoveReview | None:
    """The last mistake that took the loser from a playable position to a lost one."""
    for move in reversed(moves):
        if move.color == loser and move.loss >= MISTAKE_LOSS:
            if move.best_score.win_chance(loser) >= 35 and move.score.win_chance(loser) < 35:
                return move
    return None


def ideas_for(board: chess.Board, lines: list[Line]) -> list[dict]:
    """The engine's candidate moves in a position, each with its own explanation."""
    result = []
    for line in lines:
        if not line.moves:
            continue
        move = line.moves[0]
        rest = Line(line.score, line.moves[1:])
        loss = win_loss(lines[0].score, line.score, board.turn)
        result.append(
            {
                "san": board.san(move),
                "uci": move.uci(),
                "score": line.score.to_dict(),
                "loss": round(loss, 1),
                "line": san_line(board, line.moves),
                "points": [
                    p.to_dict() for p in explain(board, move, Grade.BEST, line, rest).points
                ],
            }
        )
    return result
