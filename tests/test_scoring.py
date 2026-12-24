import chess
import pytest

from benchmarks import accuracy
from explain_my_move.scoring import (
    Grade,
    Score,
    grade_by_loss,
    is_miss,
    mean_accuracy,
    move_accuracy,
    win_chance,
)

W, B = chess.WHITE, chess.BLACK


def test_win_chance_is_even_at_zero_and_symmetrical():
    assert win_chance(0) == 50
    assert win_chance(300) + win_chance(-300) == pytest.approx(100)
    assert 75 < win_chance(300) < 76


def test_same_pawn_loss_matters_less_when_already_winning():
    # The first version graded both of these the same.
    assert grade_by_loss(Score(cp=900), Score(cp=700), W) is Grade.GOOD
    assert grade_by_loss(Score(cp=100), Score(cp=-100), W) is Grade.MISTAKE


@pytest.mark.parametrize(
    "after, grade",
    [
        (0, Grade.EXCELLENT),
        (-40, Grade.GOOD),
        (-60, Grade.INACCURACY),
        (-120, Grade.MISTAKE),
        (-180, Grade.MISTAKE),
        (-240, Grade.BLUNDER),
    ],
)
def test_grades_from_an_equal_position(after, grade):
    assert grade_by_loss(Score(cp=0), Score(cp=after), W) is grade
    assert grade_by_loss(Score(cp=0), Score(cp=-after), B) is grade


def test_giving_checkmate_is_the_best_move():
    # The first version called every checkmate a blunder.
    assert grade_by_loss(Score(mate=1), Score(winner=W), W) is Grade.BEST
    assert grade_by_loss(Score(mate=-1), Score(winner=B), B) is Grade.BEST


def test_walking_into_mate_and_missing_mate():
    assert grade_by_loss(Score(cp=0), Score(mate=-3), W) is Grade.BLUNDER
    assert grade_by_loss(Score(cp=-1200), Score(mate=-3), W) is Grade.INACCURACY
    assert grade_by_loss(Score(mate=2), Score(cp=50), W) is Grade.BLUNDER
    assert grade_by_loss(Score(mate=2), Score(cp=1500), W) is Grade.INACCURACY


def test_a_miss_gives_back_what_the_opponent_gave_away():
    even, won = Score(cp=0), Score(cp=500)
    # The opponent blundered, and the reply let them off.
    assert is_miss(Grade.BLUNDER, won, Score(cp=20), W, earlier=even)
    assert is_miss(Grade.BLUNDER, Score(cp=-500), Score(cp=-20), B, earlier=even)
    # Ending up worse than before the gift is a plain blunder.
    assert not is_miss(Grade.BLUNDER, won, Score(cp=-300), W, earlier=even)
    # So is falling back into a lost position after getting to equality.
    assert not is_miss(Grade.BLUNDER, even, Score(cp=-500), W, earlier=Score(cp=-500))
    # And so is losing an advantage that was there all along.
    assert not is_miss(Grade.BLUNDER, won, even, W, earlier=won)
    assert not is_miss(Grade.BLUNDER, won, even, W)
    # Small slips are not misses.
    assert not is_miss(Grade.INACCURACY, won, Score(cp=400), W, earlier=even)


def test_missing_a_mate_is_a_miss_only_while_still_winning():
    assert is_miss(Grade.BLUNDER, Score(mate=3), Score(cp=600), W)
    assert not is_miss(Grade.BLUNDER, Score(mate=3), Score(cp=50), W)
    assert not is_miss(Grade.BLUNDER, Score(mate=3), Score(mate=-2), W)


def test_a_score_survives_being_saved():
    for score in (Score(cp=-37), Score(mate=4), Score(winner=B)):
        assert Score.from_dict(score.to_dict()) == score


def test_score_reads_correctly_for_both_sides():
    score = Score(mate=-3)
    assert score.mate_for(B) == 3
    assert score.mate_for(W) is None
    assert score.describe() == "Black has checkmate in 3"
    assert score.win_chance(W) < 3
    assert Score(winner=W).win_chance(B) == 0


def test_finished_games_have_a_score():
    mate = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
    stalemate = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert Score.of_finished_game(mate) == Score(winner=B)
    assert Score.of_finished_game(stalemate) == Score(cp=0)


def test_accuracy_of_a_move():
    even = Score(cp=0)
    assert move_accuracy(even, even, W) == 100
    assert move_accuracy(even, Score(cp=40), W) == 100  # the engine changed its mind
    slip, mistake, blunder = (move_accuracy(even, Score(cp=cp), W) for cp in (-30, -150, -600))
    assert 100 > slip > 80 > mistake > blunder > 0
    assert move_accuracy(even, Score(cp=150), B) == mistake
    # Two pawns matter less when a queen ahead.
    assert move_accuracy(Score(cp=900), Score(cp=700), W) > mistake


def test_accuracy_of_a_game():
    assert mean_accuracy([]) is None
    assert mean_accuracy([100.0, 100.0]) == 100
    one_blunder = mean_accuracy([100.0] * 9 + [5.0])
    assert one_blunder < 90.5 - 5  # it weighs more than in a plain average
    assert one_blunder > 50


def test_a_better_move_never_lowers_accuracy():
    for others in ([10.0] * 6, [100.0] * 6, [0.0, 60.0, 100.0]):
        results = [mean_accuracy([*others, value]) for value in range(0, 101, 10)]
        assert results == sorted(results)


def test_accuracy_is_close_to_chess_com():
    """On real games that were not used to choose the numbers."""
    games = accuracy.load(fit=False)
    found = accuracy.differences(games)
    assert len(found) >= 80
    assert accuracy.average_error(games) < 4
    assert abs(sum(found) / len(found)) < 1.5
