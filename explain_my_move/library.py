"""Stores reviewed games and works out what the player should practise.

Everything lives in one SQLite file on the user's own computer.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

from .habits import habit_of
from .review import rescore
from .scoring import mean_accuracy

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
    had REAL,
    spent REAL,
    share REAL,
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

# Added in version 3 for games with clock times: seconds left before the move,
# seconds spent on it, and the first of these as a share of the starting time.
_NEW_COLUMNS = ("had", "spent", "share")

# Days until a position comes back. Each correct answer moves it one step along,
# and a wrong answer sends it back to the start (the Leitner system).
INTERVALS = (0, 1, 3, 7, 16, 35)
# Positions that were already this lost teach nothing, so they are not practised.
HOPELESS = 15.0

# Goes up when marks or accuracy are worked out differently. Reviews saved under a
# lower number are brought up to date when the file is opened.
SCORING = 1

SERIOUS = ("Mistake", "Miss", "Blunder")
# How much of the starting time was left, from plenty to almost none.
TIME_LEFT = (
    ("More than half your time", 0.5, 1.0),
    ("Between half and a tenth", 0.1, 0.5),
    ("Less than a tenth", 0.0, 0.1),
)

_PRACTICE = """
    FROM moves m
    JOIN games g ON g.id = m.game_id AND g.side = m.side
    LEFT JOIN practice p ON p.game_id = m.game_id AND p.ply = m.ply
    WHERE m.grade IN ('Mistake', 'Miss', 'Blunder') AND m.chance >= :hopeless
"""


class Library:
    """The user's reviewed games. Safe to use from several threads."""

    def __init__(self, file: Path | str):
        self._lock = threading.RLock()
        self.set_aside: Path | None = None
        try:
            self._db = _open(file)
        except sqlite3.OperationalError:
            raise  # in use or not allowed: the file itself may be fine
        except sqlite3.DatabaseError:
            # The file is damaged. Keep it, in case it can be repaired, and start again.
            file = Path(file)
            name = f"library-damaged-{datetime.now():%Y-%m-%d-%H%M%S}{file.suffix}"
            self.set_aside = file.replace(file.with_name(name))
            self._db = _open(file)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # Games

    def save(self, pgn: str, review: dict, depth: str, engine: str, side: str | None) -> int:
        """Adds a reviewed game. Reviewing the same game again replaces the old review."""
        headers, summary = review["headers"], review["summary"]
        moves = review["moves"]
        opening = summary.get("opening")
        values = {
            "key": game_key(headers, review["start_fen"], [m["uci"] for m in moves]),
            "added": datetime.now().isoformat(timespec="seconds"),
            "played": _played_on(headers),
            "white": headers.get("White", "?"),
            "black": headers.get("Black", "?"),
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
            _save_moves(self._db, game_id, moves)
        return game_id

    def known(self, keys: list[str]) -> dict[str, int]:
        """Which of these games are already saved, by `game_key`."""
        rows = self._all(
            "SELECT id, key FROM games WHERE key IN (SELECT value FROM json_each(?))",
            (json.dumps(keys),),
        )
        return {row["key"]: row["id"] for row in rows}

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
            "clock": self._clock(),
        }

    def _clock(self) -> dict | None:
        """How the user's moves hold up as their time runs out."""
        rows = self._all(
            "SELECT m.grade, m.accuracy, m.had, m.spent, m.share FROM moves m "
            "JOIN games g ON g.id = m.game_id AND g.side = m.side "
            "WHERE m.share IS NOT NULL AND m.share > 0"
        )
        if not rows:
            return None
        groups = []
        for name, low, high in TIME_LEFT:
            group = [row for row in rows if low < row["share"] <= high]
            if group:
                serious = sum(row["grade"] in SERIOUS for row in group)
                groups.append(
                    {
                        "name": name,
                        "moves": len(group),
                        "accuracy": mean_accuracy(row["accuracy"] for row in group),
                        "serious": serious,
                    }
                )
        mistakes = [row for row in rows if row["grade"] in SERIOUS]
        return {
            "groups": groups,
            "mistakes": len(mistakes),
            "rushed": sum(_is_rushed(row) for row in mistakes),
        }

    # Practice

    def practice_in(self, game_id: int) -> list[dict]:
        """Every position from one game worth practising, whether or not it is due."""
        rows = self._all(
            f"SELECT m.*, g.white, g.black, g.played, COALESCE(p.box, 0) AS box {_PRACTICE} "
            "AND m.game_id = :game ORDER BY m.ply",
            {"hopeless": HOPELESS, "game": game_id},
        )
        return [dict(row) for row in rows]

    def practice_counts(self, today: date | None = None) -> dict:
        today = (today or date.today()).isoformat()
        row = self._all(
            f"SELECT COUNT(*) AS total, COALESCE(SUM(p.due IS NULL OR p.due <= :today), 0) AS due, "
            f"COALESCE(SUM(p.box > 0), 0) AS solved {_PRACTICE}",
            {"hopeless": HOPELESS, "today": today},
        )[0]
        return dict(row)

    def next_practice(self, today: date | None = None) -> dict | None:
        """The next position to practise.

        First the ones that have come back, then new ones with the costliest
        first, then the ones already seen today.
        """
        today = (today or date.today()).isoformat()
        rows = self._all(
            f"""
            SELECT m.*, g.white, g.black, g.played, COALESCE(p.box, 0) AS box {_PRACTICE}
                AND (p.due IS NULL OR p.due <= :today)
            ORDER BY CASE WHEN p.seen < :today THEN 0 WHEN p.seen IS NULL THEN 1 ELSE 2 END,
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
                (game_id, ply, box, due, _moment(today)),
            )
        return {"box": box, "due": due, "days": INTERVALS[box]}

    def skip(self, game_id: int, ply: int, today: date | None = None) -> None:
        """Puts a position behind the others for today. What was learned so far is kept."""
        today = today or date.today()
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO practice VALUES (?, ?, 0, ?, ?) ON CONFLICT (game_id, ply) "
                "DO UPDATE SET seen = excluded.seen",
                (game_id, ply, today.isoformat(), _moment(today)),
            )

    def _all(self, sql: str, values=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()


def _open(file: Path | str) -> sqlite3.Connection:
    db = sqlite3.connect(file, check_same_thread=False)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            db.executescript(_SCHEMA)
            there = {row["name"] for row in db.execute("PRAGMA table_info(moves)")}
            for name in _NEW_COLUMNS:
                if name not in there:
                    db.execute(f"ALTER TABLE moves ADD COLUMN {name} REAL")
            if db.execute("PRAGMA user_version").fetchone()[0] < SCORING:
                _update_scores(db)
                db.execute(f"PRAGMA user_version = {SCORING}")
    except sqlite3.Error:
        db.close()
        raise
    return db


def _save_moves(db: sqlite3.Connection, game_id: int, moves: list[dict]) -> None:
    db.execute("DELETE FROM moves WHERE game_id = ?", (game_id,))
    rows = [_move_row(game_id, move) for move in moves]
    names, slots = ", ".join(rows[0]), ", ".join(f":{name}" for name in rows[0])
    db.executemany(f"INSERT INTO moves ({names}) VALUES ({slots})", rows)


def _update_scores(db: sqlite3.Connection) -> None:
    """Gives every saved game today's marks and accuracy."""
    for (game_id,) in db.execute("SELECT id FROM games").fetchall():
        text = db.execute("SELECT review FROM games WHERE id = ?", (game_id,)).fetchone()[0]
        try:
            review = rescore(json.loads(text))
            accuracy = [review["summary"][side]["accuracy"] for side in ("white", "black")]
        except (KeyError, TypeError, ValueError):
            continue  # one odd review must not keep the app from starting
        db.execute(
            "UPDATE games SET review = ?, white_accuracy = ?, black_accuracy = ? WHERE id = ?",
            (json.dumps(review), *accuracy, game_id),
        )
        _save_moves(db, game_id, review["moves"])


def game_key(headers: dict, start_fen: str, moves: list[str]) -> str:
    """The same for the same game, so it is never saved twice."""
    names = [headers.get("White", "?"), headers.get("Black", "?")]
    identity = [*names, _full_date(headers), start_fen, *moves]
    return hashlib.sha256("\n".join(identity).encode()).hexdigest()


def _full_date(headers: dict) -> str:
    """The game's date as YYYY-MM-DD, or an empty string if it is not known."""
    for name in ("UTCDate", "Date"):
        try:
            return datetime.strptime(headers.get(name, ""), "%Y.%m.%d").date().isoformat()
        except ValueError:
            continue
    return ""


def _played_on(headers: dict) -> str:
    """As much of the date as is known: 1851-06-21, 1851-06, 1851 or nothing."""
    full = _full_date(headers)
    if full:
        return full
    part = re.fullmatch(r"(\d{4})\.(\d\d|\?\?)\.\?\?", headers.get("Date", ""))
    if not part:
        return ""
    year, month = part.groups()
    return f"{year}-{month}" if month.isdigit() and 1 <= int(month) <= 12 else year


def _moment(today: date) -> str:
    return f"{today.isoformat()}T{datetime.now():%H:%M:%S.%f}"


def _move_row(game_id: int, move: dict) -> dict:
    points = move["explanation"]["points"]
    first = points[0] if points else {"kind": None, "label": None}
    chance = move["best_score"]["win"]
    clock = move.get("clock") or {}
    spent, share = clock.get("spent"), clock.get("share")
    return {
        "game_id": game_id,
        "ply": move["ply"],
        "side": move["color"],
        "number": move["number"],
        "san": move["san"],
        "best": move["best_uci"],
        "fen": move["fen_before"],
        "phase": move["phase"],
        "grade": move["grade"],
        "bad": int(move["bad"]),
        "loss": move["loss"],
        "accuracy": move["accuracy"],
        "chance": chance if move["color"] == "white" else round(100 - chance, 1),
        "kind": first["kind"],
        "label": first["label"],
        "had": clock.get("had"),
        "spent": spent,
        "share": share,
    }


def _is_rushed(row: sqlite3.Row) -> bool:
    """Played almost at once, although there was time to think.

    Less than a hundredth of the starting time: six seconds in a ten minute game.
    """
    return row["share"] > 0.25 and row["spent"] < row["had"] / row["share"] / 100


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
