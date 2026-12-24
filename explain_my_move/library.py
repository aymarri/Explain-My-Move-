"""Stores reviewed games and works out what the player should practise.

Everything lives in one SQLite file on the user's own computer.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

from .habits import habit_of

_SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    added TEXT NOT NULL,
    played TEXT NOT NULL,
    white TEXT NOT NULL,
    black TEXT NOT NULL,
    result TEXT NOT NULL,
    opening TEXT,
    side TEXT CHECK (side IN ('white', 'black')),
    depth TEXT NOT NULL,
    engine TEXT NOT NULL,
    white_accuracy REAL,
    black_accuracy REAL,
    pgn TEXT NOT NULL,
    review TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS moves (
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL,
    side TEXT NOT NULL,
    number INTEGER NOT NULL,
    san TEXT NOT NULL,
    best TEXT,
    fen TEXT NOT NULL,
    phase TEXT NOT NULL,
    grade TEXT NOT NULL,
    bad INTEGER NOT NULL,
    loss REAL NOT NULL,
    accuracy REAL NOT NULL,
    chance REAL NOT NULL,
    kind TEXT,
    label TEXT,
    PRIMARY KEY (game_id, ply)
);
CREATE TABLE IF NOT EXISTS practice (
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL,
    box INTEGER NOT NULL DEFAULT 0,
    due TEXT NOT NULL,
    seen TEXT NOT NULL,
    PRIMARY KEY (game_id, ply)
);
"""

# Days until a position comes back. Each correct answer moves it one step along,
# and a wrong answer sends it back to the start (the Leitner system).
INTERVALS = (0, 1, 3, 7, 16, 35)
# Positions that were already this lost teach nothing, so they are not practised.
HOPELESS = 15.0

_PRACTICE = """
    FROM moves m
    JOIN games g ON g.id = m.game_id AND g.side = m.side
    LEFT JOIN practice p ON p.game_id = m.game_id AND p.ply = m.ply
    WHERE m.grade IN ('Mistake', 'Blunder') AND m.chance >= :hopeless
"""


class Library:
    """The user's reviewed games. Safe to use from several threads."""

    def __init__(self, file: Path | str):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(file, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # Games

    def save(self, pgn: str, review: dict, depth: str, engine: str, side: str | None) -> int:
        """Adds a reviewed game. Reviewing the same game again replaces the old review."""
        headers, summary = review["headers"], review["summary"]
        moves = review["moves"]
        white, black = headers.get("White", "?"), headers.get("Black", "?")
        played = _played_on(headers)
        identity = [white, black, played, review["start_fen"], *(m["uci"] for m in moves)]
        key = hashlib.sha256("\n".join(identity).encode()).hexdigest()
        opening = summary.get("opening")
        values = {
            "key": key,
            "added": datetime.now().isoformat(timespec="seconds"),
            "played": played,
            "white": white,
            "black": black,
            "result": headers.get("Result", "*"),
            "opening": opening[1] if opening else None,
            "side": side,
            "depth": depth,
            "engine": engine,
            "white_accuracy": summary["white"]["accuracy"],
            "black_accuracy": summary["black"]["accuracy"],
            "pgn": pgn,
            "review": json.dumps(review),
        }
        names = ", ".join(values)
        slots = ", ".join(f":{name}" for name in values)
        changes = ", ".join(f"{n} = excluded.{n}" for n in values if n not in ("key", "side"))
        with self._lock, self._db:
            game_id = self._db.execute(
                f"INSERT INTO games ({names}) VALUES ({slots}) ON CONFLICT (key) DO UPDATE SET "
                f"{changes}, side = COALESCE(excluded.side, games.side) RETURNING id",
                values,
            ).fetchone()["id"]
            self._db.execute("DELETE FROM moves WHERE game_id = ?", (game_id,))
            self._db.executemany(
                "INSERT INTO moves VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [_move_row(game_id, move) for move in moves],
            )
        return game_id

    def games(self) -> list[dict]:
        """Every saved game, newest first, without the full reviews."""
        rows = self._all(
            """
            SELECT id, added, played, white, black, result, opening, side, depth,
                   white_accuracy, black_accuracy,
                   (SELECT COUNT(*) FROM moves WHERE game_id = games.id) AS plies,
                   (SELECT COUNT(*) FROM moves WHERE game_id = games.id AND grade = 'Blunder'
                        AND (games.side IS NULL OR moves.side = games.side)) AS blunders
            FROM games ORDER BY played DESC, id DESC
            """
        )
        return [dict(row) for row in rows]

    def game(self, game_id: int) -> dict | None:
        rows = self._all("SELECT * FROM games WHERE id = ?", (game_id,))
        if not rows:
            return None
        game = dict(rows[0])
        game["review"] = json.loads(game["review"])
        return game

    def delete(self, game_id: int) -> bool:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM games WHERE id = ?", (game_id,)).rowcount > 0

    def set_side(self, game_id: int, side: str | None) -> bool:
        """Records which side the user played in one game."""
        if side not in ("white", "black", None):
            raise ValueError("The side must be white, black or nothing.")
        with self._lock, self._db:
            changed = self._db.execute("UPDATE games SET side = ? WHERE id = ?", (side, game_id))
            return changed.rowcount > 0

    def recognise(self, side_of: Callable[[str, str], str | None]) -> int:
        """Fills in the user's side in games where it is not known yet."""
        found = 0
        with self._lock, self._db:
            rows = self._db.execute(
                "SELECT id, white, black FROM games WHERE side IS NULL"
            ).fetchall()
            for row in rows:
                side = side_of(row["white"], row["black"])
                if side:
                    self._db.execute("UPDATE games SET side = ? WHERE id = ?", (side, row["id"]))
                    found += 1
        return found

    # Insights

    def insights(self) -> dict:
        """What the user's own games have in common."""
        games = [
            dict(r)
            for r in self._all(
                "SELECT id, played, white, black, result, opening, side, white_accuracy, "
                "black_accuracy, json_extract(review, '$.summary.' || side || '.phases') AS phases "
                "FROM games WHERE side IS NOT NULL ORDER BY played, id"
            )
        ]
        total = self._all("SELECT COUNT(*) AS n FROM games")[0]["n"]
        if not games:
            return {"games": 0, "saved": total}
        own = "FROM moves m JOIN games g ON g.id = m.game_id AND g.side = m.side"
        grades = self._all(f"SELECT m.grade, COUNT(*) AS n {own} GROUP BY m.grade")
        played = self._all(
            f"SELECT m.game_id, m.phase, COUNT(*) AS n {own} GROUP BY m.game_id, m.phase"
        )
        mistakes = self._all(
            f"SELECT m.*, g.white, g.black, g.played {own} WHERE m.bad ORDER BY m.loss DESC"
        )
        for game in games:
            game["accuracy"] = game[f"{game['side']}_accuracy"]
            game["score"] = _points(game["result"], game["side"])
            game["opponent"] = game["black" if game["side"] == "white" else "white"]
        moves = sum(row["n"] for row in grades)
        return {
            "games": len(games),
            "saved": total,
            "moves": moves,
            "accuracy": _mean([g["accuracy"] for g in games]),
            "score": Counter(
                {1: "won", 0.5: "drawn", 0: "lost"}[g["score"]]
                for g in games
                if g["score"] is not None
            ),
            "trend": [
                {k: g[k] for k in ("id", "played", "opponent", "result", "accuracy", "side")}
                for g in games
            ],
            "sides": {
                side: _mean([g["accuracy"] for g in games if g["side"] == side])
                for side in ("white", "black")
            },
            "phases": _phases(games, played),
            "grades": {r["grade"]: r["n"] for r in grades},
            "habits": _habits(mistakes),
            "openings": _openings(games),
        }

    # Practice

    def practice_counts(self, today: date | None = None) -> dict:
        today = (today or date.today()).isoformat()
        row = self._all(
            f"SELECT COUNT(*) AS total, COALESCE(SUM(p.due IS NULL OR p.due <= :today), 0) AS due, "
            f"COALESCE(SUM(p.box > 0), 0) AS solved {_PRACTICE}",
            {"hopeless": HOPELESS, "today": today},
        )[0]
        return dict(row)

    def next_practice(self, today: date | None = None) -> dict | None:
        """The next position to practise: old ones that are due, then new ones by size."""
        today = (today or date.today()).isoformat()
        rows = self._all(
            f"""
            SELECT m.*, g.white, g.black, g.played, COALESCE(p.box, 0) AS box {_PRACTICE}
                AND (p.due IS NULL OR p.due <= :today)
            ORDER BY CASE WHEN p.due < :today THEN 0 WHEN p.due IS NULL THEN 1 ELSE 2 END,
                     p.seen, m.loss DESC
            LIMIT 1
            """,
            {"hopeless": HOPELESS, "today": today},
        )
        return dict(rows[0]) if rows else None

    def practised(self, game_id: int, ply: int, solved: bool, today: date | None = None) -> dict:
        """Records an answer and decides when the position comes back."""
        today = today or date.today()
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT box FROM practice WHERE game_id = ? AND ply = ?", (game_id, ply)
            ).fetchone()
            box = min((row["box"] if row else 0) + 1, len(INTERVALS) - 1) if solved else 0
            due = (today + timedelta(days=INTERVALS[box])).isoformat()
            self._db.execute(
                "INSERT INTO practice VALUES (?, ?, ?, ?, ?) ON CONFLICT (game_id, ply) "
                "DO UPDATE SET box = excluded.box, due = excluded.due, seen = excluded.seen",
                (game_id, ply, box, due, datetime.now().isoformat()),
            )
        return {"box": box, "due": due, "days": INTERVALS[box]}

    def _all(self, sql: str, values=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()


def _played_on(headers: dict) -> str:
    """The game's date as YYYY-MM-DD, or an empty string if it is not known."""
    for name in ("UTCDate", "Date"):
        try:
            return datetime.strptime(headers.get(name, ""), "%Y.%m.%d").date().isoformat()
        except ValueError:
            continue
    return ""


def _move_row(game_id: int, move: dict) -> tuple:
    points = move["explanation"]["points"]
    first = points[0] if points else {"kind": None, "label": None}
    chance = move["best_score"]["win"]
    return (
        game_id,
        move["ply"],
        move["color"],
        move["number"],
        move["san"],
        move["best_uci"],
        move["fen_before"],
        move["phase"],
        move["grade"],
        int(move["bad"]),
        move["loss"],
        move["accuracy"],
        chance if move["color"] == "white" else round(100 - chance, 1),
        first["kind"],
        first["label"],
    )


def _mean(values: list[float | None]) -> float | None:
    known = [v for v in values if v is not None]
    return round(sum(known) / len(known), 1) if known else None


def _points(result: str, side: str) -> float | None:
    if result == "1/2-1/2":
        return 0.5
    if result not in ("1-0", "0-1"):
        return None
    return float((result == "1-0") == (side == "white"))


def _phases(games: list[dict], played: list) -> dict[str, dict]:
    """Accuracy in each phase, where a game counts by how many moves it had there."""
    accuracy = {game["id"]: json.loads(game["phases"] or "{}") for game in games}
    totals: dict[str, list[float]] = {}
    for row in played:
        value = accuracy[row["game_id"]].get(row["phase"])
        if value is not None:
            total = totals.setdefault(row["phase"], [0.0, 0])
            total[0] += value * row["n"]
            total[1] += row["n"]
    return {p: {"accuracy": round(s / n, 1), "moves": n} for p, (s, n) in totals.items()}


def _habits(mistakes: list[sqlite3.Row], examples: int = 3) -> list[dict]:
    """Weak moves grouped by habit, the costliest habit first."""
    groups = defaultdict(list)
    for row in mistakes:
        groups[habit_of(row["kind"])].append(row)
    total = sum(row["loss"] for row in mistakes) or 1
    result = []
    for habit, rows in groups.items():
        cost = sum(row["loss"] for row in rows)
        result.append(
            {
                "key": habit.key,
                "name": habit.name,
                "tip": habit.tip,
                "count": len(rows),
                "games": len({row["game_id"] for row in rows}),
                "share": round(100 * cost / total),
                "examples": [
                    {
                        k: row[k]
                        for k in ("game_id", "ply", "number", "side", "san", "label", "grade")
                    }
                    | {"opponent": row["black" if row["side"] == "white" else "white"]}
                    for row in rows[:examples]
                ],
            }
        )
    return sorted(result, key=lambda h: h["share"], reverse=True)


def _openings(games: list[dict], limit: int = 8) -> list[dict]:
    """Results by opening family, the most played first."""
    groups = defaultdict(list)
    for game in games:
        if game["opening"]:
            # "Sicilian Defense: Najdorf Variation" and its relatives count as one.
            groups[game["opening"].split(":")[0], game["side"]].append(game)
    result = []
    for (name, side), group in groups.items():
        scores = [g["score"] for g in group if g["score"] is not None]
        result.append(
            {
                "name": name,
                "side": side,
                "games": len(group),
                "score": round(100 * sum(scores) / len(scores)) if scores else None,
                "accuracy": _mean([g["accuracy"] for g in group]),
            }
        )
    return sorted(result, key=lambda o: (-o["games"], o["name"]))[:limit]
