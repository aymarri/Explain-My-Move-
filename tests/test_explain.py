import chess
import pytest

from benchmarks.facts import check, read, wrong_claims
from explain_my_move.explain import explain
from explain_my_move.scoring import Grade
from tests.conftest import ROOT, make_line


def said(fen, san, grade, best, played):
    """Explains a move. `best` and `played` are (moves, score) written by hand."""
    before = chess.Board(fen)
    move = before.parse_san(san)
    after = before.copy()
    after.push(move)
    return explain(before, move, grade, make_line(before, *best), make_line(after, *played))


def first_kind(explanation):
    return explanation.points[0].kind


def test_giving_check_is_never_described_as_being_in_check():
    # The first version said "puts your king in check" about your own checks.
    result = said(
        "4k3/8/8/8/8/8/4P3/R3K3 w Q - 0 1", "Ra8+", Grade.BEST, ("Ra8+ Kd7", 700), ("Kd7 Ra7+", 700)
    )
    text = " ".join(p.beginner for p in result.points)
    assert "your king" not in text and "Black" in text


def test_length_of_a_mate_is_counted_correctly():
    # The first version called a mate in 2 "mate in 1", and a mate in 5 "mate in 3".
    missed_now = said(
        "3r2k1/5ppp/8/8/8/8/3R1PPP/3R2K1 w - - 0 1",
        "h3",
        Grade.BLUNDER,
        ("Rxd8#", None, 1),
        ("Rxd2 Rxd2", 0),
    )
    assert missed_now.points[0].beginner == "There was checkmate on the board: Rxd8#."
    allowed = said(
        "6k1/5ppp/8/8/8/r7/1r3PPP/6K1 w - - 0 1",
        "h3",
        Grade.BLUNDER,
        ("g3", -500),
        ("Ra1+", None, -3),
    )
    assert "force checkmate in 3 moves" in allowed.points[0].beginner


def test_every_way_to_lose_a_piece_has_its_own_reason():
    cases = {
        # The knight steps onto a square a pawn covers.
        "hangs_piece": ("4k3/8/3p4/8/8/5N2/8/4K3 w - - 0 1", "Ne5", "dxe5"),
        # The bishop was already attacked and White does something else.
        "ignores_threat": ("4k3/8/8/3p4/4B3/8/P7/4K3 w - - 0 1", "a3", "dxe4"),
        # The king stops protecting the knight.
        "abandons_piece": ("3r2k1/8/8/8/8/8/3N4/4K3 w - - 0 1", "Kf1", "Rxd2"),
        # The pawn was protected.
        "bad_capture": ("4k3/8/4p3/3p4/8/2N5/8/4K3 w - - 0 1", "Nxd5", "exd5"),
    }
    for kind, (fen, san, reply) in cases.items():
        result = said(fen, san, Grade.BLUNDER, ("Kd1", 0), (reply, -400))
        assert first_kind(result) == kind, (kind, result.points)


def test_allowing_a_fork_names_the_fork():
    result = said(
        "r3k3/8/8/1N6/8/8/7p/4K3 b - - 0 1", "h1=Q+", Grade.BLUNDER, ("Kd7", 0), ("Kd2", 0)
    )
    assert result.points  # a promotion that is graded badly still gets a reason
    result = said(
        "r3k2r/8/8/1N6/8/8/8/4K3 b - - 0 1",
        "Rh2",
        Grade.BLUNDER,
        ("Kd7", -600),
        ("Nc7+ Kd7 Nxa8", 0),
    )
    assert first_kind(result) == "allows_fork"
    assert "Nc7+" in result.points[0].beginner


def test_a_quiet_sacrifice_is_explained_as_one():
    result = said(
        "4kb1r/p2n1ppp/4q3/4p1B1/4P3/1Q6/PPP2PPP/2KR4 w k - 1 16",
        "Qb8+",
        Grade.BRILLIANT,
        ("Qb8+ Nxb8 Rd8#", None, 2),
        ("Nxb8 Rd8#", None, 1),
    )
    assert first_kind(result) == "sacrifice"
    assert "Gives up the queen on purpose" in result.points[0].beginner


def test_a_smothered_mate_is_recognised():
    # Any mate by a knight crashed an early draft of version 2.
    result = said(
        "6rk/6pp/8/4N3/8/8/8/4K3 w - - 0 1", "Nf7#", Grade.BEST, ("Nf7#", None, 1), ("", 0)
    )
    assert "smothered mate" in result.points[0].beginner


def test_needless_underpromotion():
    result = said(
        "8/P6k/8/8/8/8/8/K7 w - - 0 1", "a8=N", Grade.BLUNDER, ("a8=Q Kg6", 1000), ("Kg6", 0)
    )
    assert "underpromotes" in {p.kind for p in result.points}


def test_an_idea_both_moves_share_is_not_called_missed():
    # Both knight moves bring the piece out, so developing is not what was missed.
    result = said(chess.STARTING_FEN, "Nh3", Grade.INACCURACY, ("Nf3 d5", 40), ("d5 g3", -40))
    text = " ".join(p.beginner for p in result.points)
    assert "misses Nf3. Brings the knight off" not in text


def test_the_key_capture_of_a_longer_line_is_named():
    result = said(
        "r1b1k2r/1pppb1pp/pq3n2/3PQ3/8/2N5/PPP2PPP/R1B1KB1R w KQkq - 2 12",
        "Rb1",
        Grade.BLUNDER,
        ("Bd3", 30),
        ("Qxf2+ Kxf2 Ng4+ Kg1 Nxe5", -120),
    )
    assert result.points[0].beginner == (
        "After Qxf2+, Black wins a pawn within a few moves. The key capture is Nxe5."
    )


def test_both_levels_are_always_written():
    result = said(chess.STARTING_FEN, "e4", Grade.THEORY, ("e4 e5", 30), ("e5 Nf3", 30)).to_dict()
    for point in result["points"]:
        assert point["text"]["beginner"] and point["text"]["intermediate"]


def test_the_fact_checker_catches_false_claims():
    board = chess.Board()
    assert wrong_claims("Moves the knight on g8.", [board]) == []
    assert wrong_claims("Moves the knight on g7.", [board]) == ["knight on g7"]
    assert wrong_claims("Prepares Nf3.", [board]) == []
    assert wrong_claims("Prepares Nf4 and Qxd8+.", [board]) == ["Nf4", "Qxd8+"]


@pytest.mark.parametrize(
    "fen, true, false",
    [
        ("4k3/8/8/3p4/4B3/8/8/4K3 w - - 0 1", "Attacks the bishop on e4.", "Attacks the pawn on d6."),
        ("4k3/8/2n5/1B6/8/8/8/4K3 w - - 0 1", "Pins the knight on c6: if it moves, the more "
         "valuable king on e8 can be taken.", "Pins the king on e8: if it moves, the knight on c6"),
        ("4k3/8/8/3P4/8/8/8/4K3 w - - 0 1", "a passed pawn on d5", "Takes the pawn on d5 for free. "
         "Nothing was protecting it."),
        ("4k3/2p5/8/3P4/8/8/8/R3K3 w - - 0 1", "Takes the open a-file", "a passed pawn on d5"),
        ("6k1/8/8/8/4K3/2P5/2P5/8 w - - 0 1", "two pawns stuck on the c-file.",
         "two pawns stuck on the c-file right in front of the king."),
        ("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "Threatens Ra8#.", "Threatens Ra7#."),
    ],
)  # fmt: skip
def test_the_fact_checker_understands_how_pieces_relate(fen, true, false):
    board = chess.Board(fen)
    assert wrong_claims(true, [board]) == []
    assert wrong_claims(false, [board]) != []


@pytest.mark.parametrize("part", range(4))
def test_explanations_only_mention_what_is_on_the_board(part):
    rows = read(ROOT / "tests/data/puzzles.csv")[part:800:4]
    sentences, false = check(rows)
    assert sentences > 500
    assert false == []
