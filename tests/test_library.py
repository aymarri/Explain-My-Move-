import json
import sqlite3
from datetime import date, timedelta

import pytest

from explain_my_move.habits import HABITS, habit_of
from explain_my_move.library import INTERVALS, Library, game_key
from explain_my_move.settings import Settings
from tests.test_review import FOOL_SCORES, FOOLS_MATE, reviewed

TODAY = date(2026, 1, 10)

# The tables as version 2.1 made them.
OLD_SCHEMA = """
CREATE TABLE games (id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, added TEXT NOT NULL,
    played TEXT NOT NULL, white TEXT NOT NULL, black TEXT NOT NULL, result TEXT NOT NULL,
    opening TEXT, side TEXT CHECK (side IN ('white', 'black')), depth TEXT NOT NULL,
    engine TEXT NOT NULL, white_accuracy REAL, black_accuracy REAL, pgn TEXT NOT NULL,
    review TEXT NOT NULL);
CREATE TABLE moves (game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL, side TEXT NOT NULL, number INTEGER NOT NULL, san TEXT NOT NULL,
    best TEXT, fen TEXT NOT NULL, phase TEXT NOT NULL, grade TEXT NOT NULL, bad INTEGER NOT NULL,
    loss REAL NOT NULL, accuracy REAL NOT NULL, chance REAL NOT NULL, kind TEXT, label TEXT,
    PRIMARY KEY (game_id, ply));
CREATE TABLE practice (game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL, box INTEGER NOT NULL DEFAULT 0, due TEXT NOT NULL, seen TEXT NOT NULL,
    PRIMARY KEY (game_id, ply));
"""


@pytest.fixture
def library():
    library = Library(":memory:")
    yield library
    library.close()


def add(library, side="white", white="Ann", day="2026.01.05"):
    pgn = FOOLS_MATE.replace("Ann", white).replace("[Result", f'[Date "{day}"]\n[Result')
    game, result = reviewed(pgn, FOOL_SCORES)
    return library.save(str(game), result.to_dict(), "quick", "test engine", side)


def test_saving_and_reading_back(library):
    game_id = add(library)
    assert [g["id"] for g in library.games()] == [game_id]
    game = library.game(game_id)
    assert game["played"] == "2026-01-05" and game["side"] == "white"
    assert len(game["review"]["moves"]) == 4
    assert library.game(999) is None


def test_reviewing_again_replaces_the_game_and_keeps_the_side(library):
    first = add(library)
    second = add(library, side=None)
    assert first == second
    assert len(library.games()) == 1
    assert library.game(first)["side"] == "white"


def test_deleting_a_game_removes_everything_about_it(library):
    game_id = add(library)
    library.practised(game_id, 3, True, TODAY)
    assert library.delete(game_id) and not library.delete(game_id)
    assert library.insights() == {"games": 0, "saved": 0}
    assert library.practice_counts(TODAY)["total"] == 0


def test_only_the_users_own_mistakes_are_practised(library):
    add(library, side="black")
    assert library.next_practice(TODAY) is None
    add(library, side="white")
    assert library.next_practice(TODAY)["san"] == "g4"


def test_solved_positions_come_back_later_and_later(library):
    game_id = add(library)
    day = TODAY
    for wait in INTERVALS[1:]:
        assert library.next_practice(day)["ply"] == 3
        assert library.practised(game_id, 3, True, day)["days"] == wait
        assert library.next_practice(day + timedelta(days=wait - 1)) is None
        day += timedelta(days=wait)
    assert library.practised(game_id, 3, False, day)["box"] == 0
    assert library.next_practice(day)["ply"] == 3


def test_positions_due_today_come_before_new_ones(library):
    old = add(library, day="2026.01.05")
    library.practised(old, 3, True, TODAY)
    new = add(library, white="Ann Two", day="2026.01.06")
    tomorrow = TODAY + timedelta(days=1)
    assert library.next_practice(TODAY)["game_id"] == new
    assert library.next_practice(tomorrow)["game_id"] == old
    # One that was just answered wrong waits until the others have had their turn.
    library.practised(old, 3, False, tomorrow)
    assert library.next_practice(tomorrow)["game_id"] == new


def test_skipping_moves_on_without_losing_progress(library):
    first = add(library, day="2026.01.05")
    second = add(library, white="Ann Two", day="2026.01.06")
    library.practised(first, 3, True, TODAY - timedelta(days=9))
    library.practised(first, 3, True, TODAY - timedelta(days=5))
    assert library.next_practice(TODAY)["game_id"] == first
    library.skip(first, 3, TODAY)
    assert library.next_practice(TODAY)["game_id"] == second
    library.skip(second, 3, TODAY)
    again = library.next_practice(TODAY)
    assert again["game_id"] == first and again["box"] == 2


def test_practising_one_game(library):
    first = add(library, day="2026.01.05")
    add(library, white="Ann Two", day="2026.01.06")
    library.practised(first, 3, True, TODAY)
    # Asking for one game shows its mistakes even if they are not due.
    assert [(p["game_id"], p["ply"]) for p in library.practice_in(first)] == [(first, 3)]
    assert library.practice_in(999) == []


def test_part_of_a_date_is_kept(library):
    ids = [add(library, white=str(i), day=d) for i, d in enumerate(("1852.??.??", "1851.06.??"))]
    assert [library.game(i)["played"] for i in ids] == ["1852", "1851-06"]
    assert [g["played"] for g in library.games()] == ["1852", "1851-06"]


def test_a_damaged_library_is_set_aside_not_lost(tmp_path):
    file = tmp_path / "library.db"
    file.write_bytes(b"this is not a database, but it was somebody's games" * 40)
    library = Library(file)
    assert library.games() == []
    add(library)
    library.close()
    kept = [p for p in tmp_path.iterdir() if p.name.startswith("library-damaged-")]
    assert len(kept) == 1 and kept[0].read_bytes().startswith(b"this is not a database")
    assert library.set_aside == kept[0]


def test_a_library_from_an_older_version_still_opens(tmp_path):
    file = tmp_path / "library.db"
    old = sqlite3.connect(file)
    old.executescript(OLD_SCHEMA)
    old.execute(
        "INSERT INTO games VALUES (1, 'k', '2026-01-01', '2026-01-01', 'Ann', 'Bob', '1-0', NULL, "
        "'white', 'quick', 'e', 90.0, 80.0, '1. e4', '{}')"
    )
    old.execute(
        "INSERT INTO moves VALUES (1, 1, 'white', 1, 'e4', NULL, 'fen', 'Opening', 'Best', 0, 0, "
        "100, 50, NULL, NULL)"
    )
    old.commit()
    old.close()
    library = Library(file)
    add(library, white="Ann Two")
    assert len(library.games()) == 2
    assert library.insights()["games"] == 2
    library.close()


def test_reviews_from_before_the_new_marks_are_brought_up_to_date(tmp_path):
    file = tmp_path / "library.db"
    library = Library(file)
    game_id = add(library)
    fresh = library.game(game_id)
    old = json.loads(json.dumps(fresh["review"]))
    for move in old["moves"]:
        move["grade"] = {"Theory": "Book"}.get(move["grade"], move["grade"])
        move["accuracy"] = 1.0
    for side in ("white", "black"):
        old["summary"][side] |= {"accuracy": 1.0, "grades": {}, "phases": {}}
    library._db.execute(
        "UPDATE games SET review = ?, white_accuracy = 1, black_accuracy = 1", (json.dumps(old),)
    )
    library._db.execute("UPDATE moves SET grade = 'Book', accuracy = 1")
    library._db.execute("PRAGMA user_version = 0")
    library._db.commit()
    library.close()

    library = Library(file)
    assert library.game(game_id) == fresh
    grades = {row["grade"] for row in library._all("SELECT grade FROM moves")}
    assert grades == {m["grade"] for m in fresh["review"]["moves"]}
    library.close()


def test_insights(library):
    add(library, side="white", day="2026.01.05")
    add(library, side="white", white="Ann Two", day="2026.01.06")
    data = library.insights()
    assert data["games"] == 2 and data["score"] == {"lost": 2}
    assert [t["played"] for t in data["trend"]] == ["2026-01-05", "2026-01-06"]
    one_game = library.game(1)["review"]["summary"]["white"]["phases"]["Opening"]
    assert data["phases"] == {"Opening": {"accuracy": one_game, "moves": 4}}
    assert data["habits"][0]["key"] == "checkmates"
    assert data["habits"][0]["examples"][0]["san"] == "g4"
    assert sum(h["share"] for h in data["habits"]) in range(98, 103)


def test_time_on_the_clock(library):
    # Ann's second move is a blunder, played in two of her 100 seconds.
    slow = FOOLS_MATE.replace("[Result", '[TimeControl "100"]\n[Result').replace(
        "1. f3 e5 2. g4 Qh4#",
        "1. f3 {[%clk 0:01:00]} e5 {[%clk 0:01:39]} 2. g4 {[%clk 0:00:59]} Qh4# {[%clk 0:01:38]}",
    )
    game, result = reviewed(slow, FOOL_SCORES)
    assert library.insights().get("clock") is None
    library.save(str(game), result.to_dict(), "quick", "test engine", "white")
    clock = library.insights()["clock"]
    assert [(g["name"], g["moves"], g["serious"]) for g in clock["groups"]] == [
        ("More than half your time", 2, 1)
    ]
    assert clock["mistakes"] == 1 and clock["rushed"] == 0
    rushed = slow.replace("Ann", "Ann Two").replace("0:00:59", "0:00:59.5")
    game, result = reviewed(rushed, FOOL_SCORES)
    library.save(str(game), result.to_dict(), "quick", "test engine", "white")
    assert library.insights()["clock"]["rushed"] == 1


def test_saved_games_are_recognised_in_a_new_list(library):
    game_id = add(library)
    saved = library.game(game_id)
    moves = [m["uci"] for m in saved["review"]["moves"]]
    key = game_key(saved["review"]["headers"], saved["review"]["start_fen"], moves)
    assert library.known([key, "other"]) == {key: game_id}


def test_every_habit_has_a_tip_and_unknown_problems_still_belong_somewhere():
    assert all(habit.tip.endswith(".") for habit in HABITS)
    assert habit_of("misses_fork").key == "own_chances"
    assert habit_of("allows_pin").key == "their_tactics"
    assert habit_of(None).key == "quiet_play"


def test_settings_are_kept_and_checked(tmp_path):
    settings = Settings(tmp_path)
    settings.update({"names": [" Ann ", "ann_b", "Ann"], "depth": "deep"})
    again = Settings(tmp_path)
    assert again["names"] == ["Ann", "ann_b"] and again["depth"] == "deep"
    assert again.side_of("ANN", "Bob") == "white"
    assert again.side_of("Ann", "ann_b") is None  # both are the user
    with pytest.raises(ValueError):
        again.update({"depth": "endless"})
    with pytest.raises(ValueError):
        again.update({"unknown": 1})


def test_damaged_settings_fall_back_to_defaults(tmp_path):
    (tmp_path / "settings.json").write_text("{ not json", encoding="utf-8")
    assert Settings(tmp_path)["depth"] == "standard"


def test_names_added_later_find_old_games(library, tmp_path):
    game_id = add(library, side=None)
    settings = Settings(tmp_path)
    settings.update({"names": ["ann"]})
    assert library.recognise(settings.side_of) == 1
    assert library.game(game_id)["side"] == "white"
