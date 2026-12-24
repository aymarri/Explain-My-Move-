import chess
import pytest

from explain_my_move.scoring import (
    Grade,
    Score,
    game_accuracy,
    grade_by_loss,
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
    assert grade_by_loss(Score(cp=100), Score(cp=-100), W) is Grade.BLUNDER


@pytest.mark.parametrize(
    "after, grade",
    [
        (0, Grade.EXCELLENT),
        (-40, Grade.GOOD),
        (-60, Grade.INACCURACY),
        (-120, Grade.MISTAKE),
        (-180, Grade.BLUNDER),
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


def test_accuracy():
    assert move_accuracy(0) == 100
    assert move_accuracy(10) > move_accuracy(20) > move_accuracy(60) >= 0
    perfect = game_accuracy([50, 50, 50, 50, 50])
    assert perfect[W] == perfect[B] == 100
    one_blunder = game_accuracy([50, 50, 50, 20, 20])
    assert one_blunder[W] < 90 and one_blunder[B] == 100


def test_accuracy_of_part_of_a_game():
    chances = [50, 50, 50, 20, 20, 20, 20]
    whole = game_accuracy(chances)[W]
    assert game_accuracy(chances, only={0, 1})[W] == 100
    assert game_accuracy(chances, only={2, 3})[W] < whole
    assert game_accuracy(chances, only={1})[W] is None


def test_playing_the_best_move_never_costs_accuracy():
    # The engine changing its mind after a perfect move is not the player's fault.
    assert game_accuracy([90, 70, 70], losses=[0.0, 0.0])[W] == 100
