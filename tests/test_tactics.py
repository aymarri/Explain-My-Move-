import chess
import pytest

from benchmarks.motifs import measure
from explain_my_move.exchange import exchange_value, forced_gain, settled_material, winnable
from explain_my_move.tactics import find_motifs
from tests.conftest import ROOT


def kinds(fen, san):
    board = chess.Board(fen)
    return {motif.kind for motif in find_motifs(board, board.parse_san(san))}


@pytest.mark.parametrize(
    "fen, san, value",
    [
        ("4k3/8/8/3p4/8/8/8/3RK3 w - - 0 1", "Rxd5", 1),  # nothing defends it
        ("4k3/8/4p3/3p4/8/8/8/3RK3 w - - 0 1", "Rxd5", -4),  # a pawn takes back
        ("4k3/8/4p3/3n4/4P3/8/8/4K3 w - - 0 1", "exd5", 2),  # knight for a pawn
        ("3rk3/8/8/3p4/8/8/3R4/3RK3 w - - 0 1", "Rxd5", 1),  # two attackers against one
    ],
)
def test_exchange_value(fen, san, value):
    board = chess.Board(fen)
    assert exchange_value(board, board.parse_san(san)) == value


def test_exchanges_ignore_pinned_defenders():
    # The e6 pawn cannot take back, because the rook on e1 pins it to the king.
    board = chess.Board("4k3/8/4p3/3p4/8/8/8/3RRK2 w - - 0 1")
    assert exchange_value(board, board.parse_san("Rxd5")) == 1


def test_material_is_counted_once_captures_are_over():
    board = chess.Board("r3k3/8/8/3p4/8/8/8/3RK3 w - - 0 1")
    line = [board.parse_uci("d1d5"), chess.Move.from_uci("a8a1"), chess.Move.from_uci("e1e2")]
    assert settled_material(board, line, chess.WHITE)[0] == 1


@pytest.mark.parametrize(
    "name, fen, san, kind",
    [
        ("royal fork", "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "Nc7+", "fork"),
        ("pawn fork", "4k3/8/2n1n3/8/3P4/8/8/4K3 w - - 0 1", "d5", "fork"),
        ("pin", "4k3/8/8/4n3/8/8/8/R3K3 w - - 0 1", "Ra5", None),
        ("pin to king", "4k3/8/8/4n3/8/8/8/R5K1 w - - 0 1", "Re1", "pin"),
        ("skewer", "8/8/8/k6q/8/8/8/6KR b - - 0 1", "Qxh1+", None),
        ("skewer king", "4q3/8/8/4k3/8/8/8/R5K1 w - - 0 1", "Re1+", "skewer"),
        ("double check", "4k3/8/8/8/4N3/8/8/4RK2 w - - 0 1", "Nf6+", "double_check"),
        ("discovered", "4k3/8/8/4N3/8/8/8/4RK2 w - - 0 1", "Nc4+", "discovered_check"),
        ("mate threat", "6k1/5ppp/8/8/8/8/8/K2R4 w - - 0 1", "Rd7", None),
        ("mate", "6k1/5ppp/8/8/8/8/8/K2R4 w - - 0 1", "Rd8#", "checkmate"),
    ],
)
def test_tactics(name, fen, san, kind):
    found = kinds(fen, san)
    if kind:
        assert kind in found, name
    else:
        assert not found & {"fork", "pin", "skewer"}, name


@pytest.mark.parametrize(
    "fen, san",
    [
        # Each of these was called a fork by the first version.
        ("4k3/ppp2ppp/8/3p4/8/2N5/PPP2PPP/4K3 w - - 0 1", "Nxd5"),
        ("rnbqkb1r/ppp2ppp/3p1n2/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 4", "Nxe5"),
    ],
)
def test_attacking_two_defended_things_is_not_a_fork(fen, san):
    assert "fork" not in kinds(fen, san)


def test_a_pin_that_was_there_before_is_not_credited_to_the_move():
    # The bishop already pinned the knight. Moving a pawn adds nothing.
    assert "pin" not in kinds("4k3/8/2n5/1B6/8/8/P7/4K3 w - - 0 1", "a3")


def test_a_fork_that_loses_the_forking_piece_is_not_praised():
    # The bishop on b6 simply takes the knight.
    assert "fork" not in kinds("r3k3/8/1b6/1N6/8/8/8/4K3 w - - 0 1", "Nc7+")


def test_forced_gain_checks_every_reply():
    board = chess.Board("r3k3/2N5/8/8/8/8/8/4K3 b - - 1 1")
    assert forced_gain(board, chess.WHITE) >= 4
    assert winnable(board, chess.WHITE).get(chess.A8, 0) >= 2


def test_against_puzzles_labelled_by_lichess(tmp_path):
    """Guards the accuracy published in the README, on a part of the same file."""
    lines = (ROOT / "tests/data/puzzles.csv").read_text(encoding="utf-8").splitlines(True)
    part = tmp_path / "part.csv"
    part.write_text("".join(lines[:1501]), encoding="utf-8")
    results = measure(part)
    for label, precision, recall in [
        ("fork", 0.84, 0.88),
        ("pin", 0.65, 0.38),
        ("skewer", 0.55, 0.78),
        ("discoveredAttack", 0.65, 0.55),
        ("hangingPiece", 0.60, 0.42),
    ]:
        assert results[label]["precision"] >= precision, label
        assert results[label]["recall"] >= recall, label
