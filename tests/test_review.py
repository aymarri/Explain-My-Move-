import io

import chess
import chess.pgn
import pytest

from explain_my_move.annotate import annotated_pgn
from explain_my_move.explain import Line
from explain_my_move.openings import in_book, opening_name
from explain_my_move.review import (
    BadGame,
    GameReview,
    game_phase,
    judge_move,
    read_game,
    read_position,
    review_game,
)
from explain_my_move.scoring import Grade, Score
from tests.conftest import make_line

FOOLS_MATE = '[White "Ann"]\n[Black "Bob"]\n[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1'
OPERA = """[White "Paul Morphy"] [Black "Duke Karl"] [Result "1-0"]

1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7
8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7
14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0"""


def fake_engine(scores):
    """Stands in for Stockfish: gives each position the next score in the list."""

    def analyse_all(boards):
        for board, score in zip(boards, scores, strict=True):
            if board.is_game_over():
                yield [Line(Score.of_finished_game(board), ())]
            else:
                yield [Line(score, (next(iter(board.legal_moves)),))]

    return analyse_all


def reviewed(pgn, scores):
    game = read_game(pgn)
    result = GameReview(dict(game.headers), game.board().fen())
    result.moves = list(review_game(game, fake_engine(scores)))
    return game, result


FOOL_SCORES = [Score(cp=30), Score(cp=-60), Score(cp=-50), Score(mate=-1), Score(winner=False)]


def test_reviewing_a_whole_game():
    _, result = reviewed(FOOLS_MATE, FOOL_SCORES)
    grades = [m.grade for m in result.moves]
    assert grades[2] is Grade.BLUNDER and grades[3] is Grade.BEST
    assert result.moves[3].explanation.points[0].kind == "checkmate"
    summary = result.summary()
    assert summary["story"].startswith("The game turned on 2.g4.")
    assert summary["white"]["accuracy"] < summary["black"]["accuracy"]
    assert 3 in summary["key_plies"]


def test_story_when_the_loser_was_winning():
    # Lost on time, for example. It must not claim the winner played better.
    _, result = reviewed(
        '[Result "0-1"]\n\n1. e4 e5 2. Nf3 f6 0-1', [Score(cp=c) for c in (20, 20, 20, 20, 300)]
    )
    assert "White was not losing on the board" in result.summary()["story"]


def test_a_game_with_a_blunder_is_never_called_clean():
    # Losing a forced mate costs little winning chance here, but it is a missed win.
    scores = [Score(mate=9)] * 5 + [Score(cp=650)] * 2
    _, result = reviewed("1. e4 e5 2. Nf3 f6 3. Na3 Na6 *", scores)
    grades = result.summary()["white"]["grades"]
    assert grades.get("Miss") == 1
    assert "clean" not in result.summary()["story"]


def test_the_only_legal_move_is_never_blamed():
    before = chess.Board("k7/8/8/8/8/8/1r6/K6r w - - 0 1")
    move = before.parse_san("Kxb2")
    after = before.copy()
    after.push(move)
    judged = judge_move(before, move, [make_line(before, "Kxb2", 0)], [make_line(after, "", -900)])
    assert judged.grade is Grade.FORCED


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "Paste a game first"),
        ("hello there", "No moves were found"),
        ("1. e4 e5 2. Ke3", "could not be read"),
        ("1. e4 -- 2. d4 d5", "skips a move"),
        ('[Variant "Atomic"]\n\n1. e4 e5', "variants"),
    ],
)
def test_unreadable_games_say_what_is_wrong(text, message):
    with pytest.raises(BadGame, match=message):
        read_game(text)


@pytest.mark.parametrize(
    "fen", ["nonsense", "8/8/8/8/8/8/8/8 w - - 0 1", "kk6/8/8/8/8/8/8/K7 w - - 0 1"]
)
def test_impossible_positions_are_refused(fen):
    with pytest.raises(BadGame):
        read_position(fen)


@pytest.mark.parametrize(
    "fen, words",
    [
        ("8/8/8/8/8/8/8/K7 w - - 0 1", "Each side needs a king"),
        ("k6P/8/8/8/8/8/8/K7 w - - 0 1", "pawn cannot stand"),
        ("k6R/8/8/8/8/8/8/K7 w - - 0 1", "Black is in check, but it is not Black's turn"),
        ("k7/8/8/8/8/8/8/K7 w KQ - 0 1", "Castling needs"),
        ("k7/pppppppp/p7/8/8/8/8/K7 w - - 0 1", "more pieces than"),
    ],
)
def test_a_position_that_cannot_happen_says_why(fen, words):
    with pytest.raises(BadGame, match=words):
        read_position(fen)


def test_openings():
    board = chess.Board()
    for san in "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6".split():
        board.push_san(san)
    assert in_book(board)
    assert opening_name(board) == ("B90", "Sicilian Defense: Najdorf Variation")


def test_phases_never_go_backwards():
    assert game_phase(chess.Board()) == "Opening"
    assert game_phase(chess.Board(), "Middlegame") == "Middlegame"
    assert game_phase(chess.Board("8/5k2/8/8/8/3K4/4P3/8 w - - 0 1")) == "Endgame"


def test_annotated_pgn_can_be_read_back():
    game, result = reviewed(FOOLS_MATE, FOOL_SCORES)
    text = annotated_pgn(game, result.to_dict())
    again = chess.pgn.read_game(io.StringIO(text))
    assert not again.errors
    assert [m.uci() for m in again.mainline_moves()] == ["f2f3", "e7e5", "g2g4", "d8h4"]
    assert again.headers["White"] == "Ann"
    blunder = list(again.mainline())[2]
    assert chess.pgn.NAG_BLUNDER in blunder.nags
    assert blunder.comments[0].startswith("Blunder. Allows")
    assert len(blunder.parent.variations) == 2  # the better move is there as a side line


def test_real_engine_finds_the_famous_moves(engine):
    game = read_game(OPERA)
    moves = list(review_game(game, lambda boards: (engine.analyse(b, "quick") for b in boards)))
    by_name = {f"{m.number}{'w' if m.color else 'b'}": m for m in moves}
    assert by_name["16w"].grade is Grade.BRILLIANT
    assert by_name["16w"].explanation.points[0].kind == "sacrifice"
    assert by_name["17w"].grade is Grade.BEST
    assert by_name["9b"].grade.is_bad


def test_real_engine_gives_the_same_answer_twice(engine):
    board = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3")
    assert engine.analyse(board, "quick") == engine.analyse(board, "quick")


def test_engine_handles_finished_games(engine):
    board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert engine.analyse(board) == [Line(Score(cp=0), ())]


def trap(second_best: int, played: int = -20):
    """4.Ng5 in a Four Knights game, with the score after Black's best and second best answer."""
    before = chess.Board("rnbqk2r/ppppbppp/5n2/4p3/4P3/2N2N2/PPPP1PPP/R1BQKB1R w KQkq - 0 4")
    move = before.parse_san("Ng5")
    after = before.copy()
    after.push(move)
    best = [make_line(before, "Bc4", 40)]
    return judge_move(
        before, move, best, [make_line(after, "h6", played), make_line(after, "d6", second_best)]
    )


def test_a_tricky_move_has_only_one_good_answer():
    judged = trap(second_best=150)
    assert judged.grade is Grade.TRICKY and not judged.grade.is_bad
    assert judged.explanation.points[0].beginner == (
        "Sets a problem. h6 is the only good answer, and any other is a mistake."
    )
    assert judged.explanation.better_move == "Bc4"
    # Not when another answer is fine, nor when a mistake would only make the game equal.
    assert trap(second_best=20).grade is Grade.INACCURACY
    assert trap(second_best=60, played=-60).grade is Grade.INACCURACY
    # A real mistake stays one, however hard it is to punish.
    assert trap(second_best=300, played=-150).grade is Grade.MISTAKE


def test_a_tricky_move_is_marked_in_the_pgn():
    assert Grade.TRICKY.symbol == "!?" and Grade.TRICKY.nag == 5
