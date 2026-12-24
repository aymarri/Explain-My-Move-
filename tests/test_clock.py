import io

import chess.pgn
import pytest

from explain_my_move.clock import think_times, time_control


def game(control, moves):
    return chess.pgn.read_game(io.StringIO(f'[TimeControl "{control}"]\n\n{moves} *'))


@pytest.mark.parametrize(
    "text, expected",
    [
        ("600", (600, 0)),
        ("180+2", (180, 2)),
        ("60+0.5", (60, 0.5)),
        ("1/86400", None),
        ("40/7200:3600", None),
        ("-", None),
        ("?", None),
        ("", None),
        ("0", None),
    ],
)
def test_time_controls(text, expected):
    assert time_control(text) == expected


def test_time_spent_counts_the_seconds_added():
    times = think_times(
        game("60+2", "1. e4 {[%clk 0:01:00]} e5 {[%clk 0:00:52]} 2. Nf3 {[%clk 0:00:41.5]}")
    )
    assert times[0] == {"had": 60, "left": 60.0, "spent": 2.0, "share": 1.0}
    assert times[1]["spent"] == 10.0
    assert times[2] == {"had": 60.0, "left": 41.5, "spent": 20.5, "share": 1.0}


def test_games_without_clocks_or_with_gaps():
    assert think_times(game("60", "1. e4 e5")) == [None, None]
    times = think_times(game("60", "1. e4 e5 {[%clk 0:00:58]} 2. Nf3 {[%clk 0:00:50]}"))
    assert times[0] is None
    assert times[2]["spent"] is None  # the time before it is not known
    daily = think_times(game("1/86400", "1. e4 {[%clk 23:00:00]} e5 {[%clk 22:00:00]}"))
    assert daily[0]["left"] == 82800 and daily[0]["share"] is None
