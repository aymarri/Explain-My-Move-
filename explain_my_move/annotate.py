"""Writes a reviewed game back to PGN, so any chess program can open it."""

from __future__ import annotations

import chess
import chess.engine
import chess.pgn

from .points import BEGINNER, INTERMEDIATE


def annotated_pgn(pgn_game: chess.pgn.Game, review: dict, level: str = INTERMEDIATE) -> str:
    """The game with grades, comments and the better line after each weak move."""
    if level not in (BEGINNER, INTERMEDIATE):
        raise ValueError(f"Unknown level: {level}")
    game = chess.pgn.Game.from_board(pgn_game.board())
    game.headers.clear()
    game.headers.update(pgn_game.headers)
    game.headers["Annotator"] = "Explain My Move"
    story = review.get("summary", {}).get("story")
    if story:
        game.comments = [story]

    node = game
    for move, original in zip(review["moves"], pgn_game.mainline()):
        parent = node
        node = parent.add_variation(chess.Move.from_uci(move["uci"]))
        nag = _NAGS.get(move["symbol"])
        if nag:
            node.nags.add(nag)
        if move["bad"] or move["symbol"]:
            node.comments = [_comment(move, level)]
        _set_eval(node, move["score"])
        if original.clock() is not None:
            node.set_clock(original.clock())
        if move["bad"]:
            _add_line(parent, move["explanation"]["better_line"])
    return str(game) + "\n"


_NAGS = {
    "!": chess.pgn.NAG_GOOD_MOVE,
    "?": chess.pgn.NAG_MISTAKE,
    "!!": chess.pgn.NAG_BRILLIANT_MOVE,
    "??": chess.pgn.NAG_BLUNDER,
    "!?": chess.pgn.NAG_SPECULATIVE_MOVE,
    "?!": chess.pgn.NAG_DUBIOUS_MOVE,
}


def _comment(move: dict, level: str) -> str:
    said = move["explanation"]
    parts = [f"{move['grade']}."] + [point["text"][level] for point in said["points"]]
    if move["bad"] and said["better_move"]:
        reasons = " ".join(point["text"][level] for point in said["better_points"][:1])
        parts.append(f"Better was {said['better_move']}. {reasons}".strip())
    # Braces would end the comment early.
    return " ".join(parts).replace("{", "(").replace("}", ")")


def _set_eval(node: chess.pgn.ChildNode, score: dict) -> None:
    if score["mate"] is not None:
        value = chess.engine.Mate(score["mate"])
    elif score["cp"] is not None:
        value = chess.engine.Cp(score["cp"])
    else:
        return
    node.set_eval(chess.engine.PovScore(value, chess.WHITE))


def _add_line(parent: chess.pgn.GameNode, line: list[str]) -> None:
    """Adds the better line as a side variation, up to three moves each."""
    board = parent.board()
    node = parent
    for san in line[:6]:
        try:
            move = board.push_san(san)
        except ValueError:
            return
        node = node.add_variation(move)
