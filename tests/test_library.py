from datetime import date, timedelta

import pytest

from explain_my_move.habits import HABITS, habit_of
from explain_my_move.library import INTERVALS, Library
from explain_my_move.settings import Settings
from tests.test_review import FOOL_SCORES, FOOLS_MATE, reviewed

TODAY = date(2026, 1, 10)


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
