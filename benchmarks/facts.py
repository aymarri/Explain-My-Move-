"""Checks that explanations only say things that are true on the board.

    python benchmarks/facts.py

Every Lichess puzzle starts with a real blunder and then shows how it was
punished. This explains both, and then checks each sentence:

* "knight on d5" needs a knight on d5 in the position before the move, after
  it, or in one of the lines being discussed;
* a move such as Nxe5 has to be legal in one of those positions, or be a real
  threat if the other side could move twice. With + it has to give check and
  with # it has to be checkmate;
* claims about how pieces relate, such as "attacks the rook on h1", "nothing
  protects it", "passed pawn", "open file" or "in front of the king", are worked
  out again here with separate code, so a mistake in the rules cannot hide.

It does not check judgement, such as whether the reason given is the most
important one.

Published tests found that GPT-4o breaks these rules in 46% of its comments on
chess moves (https://arxiv.org/abs/2410.20811).
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from explain_my_move.explain import Line, explain  # noqa: E402
from explain_my_move.scoring import Grade, Score  # noqa: E402

PLACED = re.compile(r"\b(pawn|knight|bishop|rook|queen|king) on ([a-h][1-8])\b")
MOVE = re.compile(
    r"(?<![\w.])(O-O(?:-O)?|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|(?:[a-h]x)?[a-h][1-8]=[QRBN]|[a-h]x[a-h][1-8])"
    r"(?![\w=])([+#]?)"
)
FILES = "abcdefgh"


def _attacked(board: chess.Board, name: str, square: str) -> bool:
    """Is there such a piece on that square, and can an enemy piece capture on it?"""
    target = chess.parse_square(square)
    piece = board.piece_at(target)
    if piece is None or chess.piece_name(piece.piece_type) != name:
        return False
    return bool(board.attackers(not piece.color, target))


def _undefended(board: chess.Board, name: str, square: str) -> bool:
    """Can the piece be captured without any legal recapture?"""
    if not _attacked(board, name, square):
        return False
    target = chess.parse_square(square)
    for view in _both_turns(board):
        for move in view.legal_moves:
            if move.to_square == target:
                after = view.copy()
                after.push(move)
                if not any(reply.to_square == target for reply in after.legal_moves):
                    return True
    return False


def _hangs(board: chess.Board, san: str) -> bool:
    """Is the move legal, onto a square its victim's own side does not protect?"""
    for view in _both_turns(board):
        try:
            target = view.parse_san(san).to_square
        except ValueError:
            continue
        if not view.attackers(not view.turn, target):
            return True
    return False


def _pinned(board: chess.Board, name: str, square: str, behind: str, last: str) -> bool:
    """Does taking the first piece away open an attack on the second?"""
    first, second = chess.parse_square(square), chess.parse_square(last)
    piece, target = board.piece_at(first), board.piece_at(second)
    if piece is None or target is None or piece.color != target.color:
        return False
    if (name, behind) != (
        chess.piece_name(piece.piece_type),
        chess.piece_name(target.piece_type),
    ):
        return False
    before = board.attackers(not piece.color, second)
    view = board.copy()
    view.remove_piece_at(first)
    return bool(view.attackers(not piece.color, second) - before)


def _trapped(board: chess.Board, name: str, square: str) -> bool:
    """A square no enemy attacks would be safe, so there must not be one."""
    if not _attacked(board, name, square):
        return False
    start = chess.parse_square(square)
    for view in _both_turns(board):
        if view.color_at(start) != view.turn:
            continue
        for move in view.legal_moves:
            if move.from_square == start:
                after = view.copy()
                after.push(move)
                if not after.attackers(after.turn, move.to_square):
                    return False
    return True


def _passed(board: chess.Board, square: str) -> bool:
    pawn = chess.parse_square(square)
    if board.piece_type_at(pawn) != chess.PAWN:
        return False
    color = board.color_at(pawn)
    file, rank = chess.square_file(pawn), chess.square_rank(pawn)
    for enemy in board.pieces(chess.PAWN, not color):
        ahead = chess.square_rank(enemy) - rank
        if abs(chess.square_file(enemy) - file) <= 1 and (ahead > 0) == color and ahead:
            return False
    return True


def _pawns_on(board: chess.Board, letter: str) -> tuple[int, int]:
    file = chess.BB_FILES[FILES.index(letter)]
    return tuple(len(board.pieces(chess.PAWN, c) & file) for c in chess.COLORS)


def _doubled(board: chess.Board, letter: str, shelter: str | None) -> bool:
    for color, count in zip(chess.COLORS, _pawns_on(board, letter), strict=True):
        if count >= 2 and (not shelter or _covers_king(board, color, FILES.index(letter))):
            return True
    return False


def _covers_king(board: chess.Board, color: chess.Color, file: int | None = None) -> bool:
    """Is a pawn standing at most two ranks ahead of the king, on its file or the next?"""
    king = board.king(color)
    for pawn in board.pieces(chess.PAWN, color):
        ahead = (chess.square_rank(pawn) - chess.square_rank(king)) * (1 if color else -1)
        near = abs(chess.square_file(pawn) - chess.square_file(king)) <= 1
        if near and 1 <= ahead <= 2 and file in (None, chess.square_file(pawn)):
            return True
    return False


def _castled_behind_pawns(board: chess.Board) -> bool:
    homes = {chess.WHITE: (chess.G1, chess.C1), chess.BLACK: (chess.G8, chess.C8)}
    return any(board.king(c) in homes[c] and _covers_king(board, c) for c in chess.COLORS)


PIECE = r"(pawn|knight|bishop|rook|queen|king) on ([a-h][1-8])"
RELATIONS = [
    (rf"\b[Aa]ttacks the (?:central )?{PIECE}", _attacked),
    (r"Moves the (\w+) out of danger. It was attacked on ([a-h][1-8])", _attacked),
    (rf"The {PIECE} was already under attack", _attacked),
    (rf"Takes the {PIECE} for free. Nothing was protecting it", _undefended),
    (rf"Wins the undefended {PIECE}", _undefended),
    (r"can win it with ([^\s:]+?)[+#]?: nothing protects it", _hangs),
    (rf"Pins the {PIECE}: if it moves, the (?:more valuable )?{PIECE}", _pinned),
    (rf"Traps the {PIECE}", _trapped),
    (r"passed pawn (?:on|to) ([a-h][1-8])", _passed),
    (r"([a-h])-file, which has no pawns", lambda b, f: _pawns_on(b, f) == (0, 0)),
    (r"the open ([a-h])-file", lambda b, f: _pawns_on(b, f) == (0, 0)),
    (r"half-open ([a-h])-file", lambda b, f: _pawns_on(b, f).count(0) == 1),
    (
        r"([a-h])-file, where only (White|Black) has a pawn",
        lambda b, f, who: (
            _pawns_on(b, f)[who == "Black"] > 0 and _pawns_on(b, f)[who == "White"] == 0
        ),
    ),
    (r"two pawns stuck on the ([a-h])-file( right in front of the king)?", _doubled),
    (r"doubled on the ([a-h])-file(?: after \S+)?( right in front of the king)?", _doubled),
    (r"tucks the king away behind its pawns", _castled_behind_pawns),
]
RELATIONS = [(re.compile(pattern), holds) for pattern, holds in RELATIONS]


def positions(start: chess.Board, moves) -> list[chess.Board]:
    """The position before a line and after each of its moves."""
    result, view = [start.copy()], start.copy()
    for move in moves:
        if not view.is_legal(move):
            break
        view.push(move)
        result.append(view.copy())
    return result


def wrong_claims(text: str, boards: list[chess.Board]) -> list[str]:
    """Everything a sentence mentions that is not true in any of the positions."""
    wrong = []
    for name, square in PLACED.findall(text):
        wanted = chess.PIECE_NAMES.index(name)
        if not any(b.piece_type_at(chess.parse_square(square)) == wanted for b in boards):
            wrong.append(f"{name} on {square}")
    for san, sign in MOVE.findall(text):
        if not any(_possible(board, san, sign) for board in boards):
            wrong.append(san + sign)
    for pattern, holds in RELATIONS:
        for match in pattern.finditer(text):
            if not any(holds(board, *match.groups()) for board in boards):
                wrong.append(match.group())
    return wrong


def _both_turns(board: chess.Board) -> list[chess.Board]:
    """The position, and the same position with the other side to move."""
    views = [board]
    if not board.is_check():
        threat = board.copy()
        threat.push(chess.Move.null())
        views.append(threat)
    return views


def _possible(board: chess.Board, san: str, sign: str = "") -> bool:
    for view in _both_turns(board):
        try:
            move = view.parse_san(san)
        except ValueError:
            continue
        after = view.copy()
        after.push(move)
        if (sign != "#" or after.is_checkmate()) and (sign != "+" or after.is_check()):
            return True
    return False


def cases(row: dict):
    """The blunder that starts a puzzle, and the first move of its solution."""
    before = chess.Board(row["fen"])
    blunder, *solution = (chess.Move.from_uci(uci) for uci in row["moves"].split())
    solver = not before.turn
    winning = Score(cp=600 if solver else -600)
    level = Score(cp=0)
    # Any other legal move stands in for what should have been played.
    other = next((m for m in before.legal_moves if m != blunder), blunder)
    punished = Line(winning, tuple(solution))
    yield before, blunder, Grade.BLUNDER, Line(level, (other,)), punished
    after = before.copy()
    after.push(blunder)
    yield after, solution[0], Grade.BEST, punished, Line(winning, tuple(solution[1:]))


def check(rows: list[dict]) -> tuple[int, list[tuple[str, str, list[str]]]]:
    """Counts the sentences written and collects every false one."""
    sentences, false = 0, []
    for row in rows:
        for before, move, grade, best, played in cases(row):
            said = explain(before, move, grade, best, played)
            boards = positions(before, best.moves) + positions(before, (move, *played.moves))
            for point in (*said.points, *said.better_points):
                for text in (point.beginner, point.intermediate):
                    sentences += 1
                    wrong = wrong_claims(text, boards)
                    if wrong:
                        false.append((row["id"], text, wrong))
    return sentences, false


def read(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def main() -> None:
    parser = argparse.ArgumentParser(description="Checks explanations against the board.")
    parser.add_argument(
        "puzzles", nargs="?", type=Path, default=ROOT / "tests" / "data" / "puzzles.csv"
    )
    args = parser.parse_args()
    rows = read(args.puzzles)
    with ProcessPoolExecutor() as workers:
        parts = list(workers.map(check, [rows[i::32] for i in range(32)]))
    sentences = sum(count for count, _ in parts)
    false = [claim for _, claims in parts for claim in claims]
    for puzzle, text, wrong in false[:20]:
        print(f"{puzzle}: {', '.join(wrong)} in: {text}")
    print(f"{sentences} sentences, {len(false)} say something that is not true")


if __name__ == "__main__":
    main()
