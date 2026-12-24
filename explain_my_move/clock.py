"""Works out how long each player thought, from the clock times in a PGN.

Lichess and Chess.com write the time left after every move, as {[%clk 0:02:59]}.
"""

from __future__ import annotations

import re

import chess
import chess.pgn

_CONTROL = re.compile(r"(\d+)(?:\+(\d+(?:\.\d+)?))?")


def time_control(text: str) -> tuple[int, float] | None:
    """Starting time and seconds added per move, or None for anything unusual.

    Daily games ("1/86400") and tournament controls ("40/7200:3600") have no
    single starting time to compare with.
    """
    match = _CONTROL.fullmatch(text.strip())
    if not match or int(match[1]) == 0:
        return None
    return int(match[1]), float(match[2] or 0)


def think_times(game: chess.pgn.Game) -> list[dict | None]:
    """For every move: seconds left before (`had`) and after it (`left`), seconds
    `spent`, and the `share` of the starting time left before it.

    None for a move without a clock time.
    """
    control = time_control(game.headers.get("TimeControl", ""))
    start, added = control or (None, 0.0)
    before: dict[chess.Color, float | None] = {chess.WHITE: start, chess.BLACK: start}
    result: list[dict | None] = []
    for node in game.mainline():
        mover, left = not node.turn(), node.clock()
        if left is None:
            before[mover] = None
            result.append(None)
            continue
        had = before[mover]
        result.append(
            {
                "had": had,
                "left": round(left, 1),
                "spent": None if had is None else round(max(0.0, had + added - left), 1),
                "share": None if had is None or not start else round(min(1.0, had / start), 3),
            }
        )
        before[mover] = left
    return result
