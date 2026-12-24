import mimetypes
import threading
import time
from dataclasses import replace

import pytest

from explain_my_move.engine import EngineMissing
from explain_my_move.explain import Line
from explain_my_move.review import judge_move
from explain_my_move.scoring import Grade, Score
from explain_my_move.server import Visitors, create_app
from tests.test_review import FOOLS_MATE


class FakeEngines:
    """Answers at once: every position is level, unless there is a mate in one."""

    name = "fake"
    ready = True

    def path(self):
        return "/fake" if self.ready else None

    def for_reviews(self):
        return self

    def analyse_all(self, boards, depth):
        return iter(self.look(list(boards), depth))

    def look(self, boards, depth):
        if not self.ready:
            raise EngineMissing("Stockfish is not installed yet.")
        return [self.answer(board) for board in boards]

    def answer(self, board):
        if board.is_game_over():
            return [Line(Score.of_finished_game(board), ())]
        moves = list(board.legal_moves)
        for move in moves:
            if board.gives_checkmate(move):
                return [Line(Score(mate=1 if board.turn else -1), (move,))]
        return [Line(Score(cp=0), (move,)) for move in moves[:3]]

    def rest(self):
        pass

    def close(self):
        pass


@pytest.fixture
def engines():
    return FakeEngines()


@pytest.fixture
def client(tmp_path, engines):
    def games(site, player, limit):
        return [{"white": player, "pgn": FOOLS_MATE}]

    return create_app(tmp_path, games, engines, lambda: "99.0.0").test_client()


def wait_for(client, job_id):
    for _ in range(200):
        job = client.get(f"/api/jobs/{job_id}").json
        if job["status"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.02)
    raise AssertionError("the job never finished")


def review(client, **extra):
    started = client.post("/api/review", json={"pgn": FOOLS_MATE, **extra}).json
    return wait_for(client, started["job"]["id"])["result"]["game_id"]


def test_reviewing_saving_and_exporting(client):
    started = client.post("/api/review", json={"pgn": FOOLS_MATE, "side": "white"}).json
    assert [m["san"] for m in started["game"]["moves"]] == ["f3", "e5", "g4", "Qh4#"]
    job = wait_for(client, started["job"]["id"])
    assert job["status"] == "done" and len(job["items"]) == 4
    game_id = job["result"]["game_id"]
    assert client.get("/api/games").json["games"][0]["side"] == "white"
    saved = client.get(f"/api/games/{game_id}").json
    assert saved["review"]["moves"][3]["grade"] == "Best"
    export = client.get(f"/api/games/{game_id}/pgn")
    assert "attachment" in export.headers["Content-Disposition"] and b"Qh4#" in export.data
    assert client.delete(f"/api/games/{game_id}", json={}).json == {"ok": True}
    assert client.get(f"/api/games/{game_id}").status_code == 404


def test_long_files_say_that_there_is_more(client, monkeypatch):
    monkeypatch.setattr("explain_my_move.server.MAX_LISTED", 2)
    three = client.post("/api/read", json={"pgn": "\n\n".join([FOOLS_MATE] * 3)}).json
    two = client.post("/api/read", json={"pgn": "\n\n".join([FOOLS_MATE] * 2)}).json
    assert (len(three["games"]), three["more"]) == (2, True)
    assert (len(two["games"]), two["more"]) == (2, False)


def test_trying_moves_and_lines(client):
    move = client.post("/api/move", json={"fen": "", "move": "e2e4"}).json
    assert move["san"] == "e4" and move["explanation"]["points"]
    line = client.post("/api/line", json={"fen": "", "moves": ["e4", "e5", "Nf3"]}).json["moves"]
    assert [m["number"] for m in line] == [1, 1, 2]
    ideas = client.post("/api/ideas", json={"fen": ""}).json
    assert len(ideas["ideas"]) == 3 and ideas["turn"] == "white"


def test_legal_moves(client):
    data = client.get("/api/legal?fen=").json
    assert data["targets"]["e2"] == ["e3", "e4"] or set(data["targets"]["e2"]) == {"e3", "e4"}
    promotion = client.get("/api/legal?fen=8/P6k/8/8/8/8/8/K7 w - - 0 1").json
    assert promotion["targets"]["a7"] == ["a8"]  # four promotions, but one square


def test_practice_answers(client, engines):
    game_id = review(client, side="white")
    body = {"game_id": game_id, "ply": 3, "move": "g2g4"}
    # Playing the same mistake again is pointed out, but not held against anyone.
    assert client.post("/api/practice", json=body).json == {"repeated": True}
    solved = client.post("/api/practice", json={**body, "move": "e2e4"}).json
    assert solved["solved"] is True and solved["plan"]["days"] == 1
    again = client.post("/api/practice", json={**body, "move": "d2d4", "first": False}).json
    assert again["plan"] is None  # only the first answer counts


@pytest.mark.parametrize("loss, solved", [(3.0, True), (8.0, False)])
def test_a_tricky_inaccuracy_does_not_solve_a_puzzle(client, monkeypatch, loss, solved):
    game_id = review(client, side="white")

    def judge(*lines):
        return replace(judge_move(*lines), grade=Grade.TRICKY, loss=loss)

    monkeypatch.setattr("explain_my_move.server.judge_move", judge)
    body = {"game_id": game_id, "ply": 3, "move": "e2e4"}
    assert client.post("/api/practice", json=body).json["solved"] is solved


def test_giving_up_in_practice_shows_what_happened(client, engines):
    game_id = review(client, side="white")
    engines.ready = False  # the answer is already in the review
    body = {"game_id": game_id, "ply": 3, "give_up": True}
    answer = client.post("/api/practice", json=body).json
    assert answer["solved"] is False and answer["move"]["san"] == "g4"
    assert client.get("/api/practice").json["counts"] == {"total": 1, "due": 1, "solved": 0}


def test_a_running_review_can_be_opened_again(client):
    started = client.post("/api/review", json={"pgn": FOOLS_MATE, "side": "white"}).json
    again = client.get(f"/api/review/{started['job']['id']}").json
    assert again["game"] == started["game"] and again["side"] == "white"
    assert client.get("/api/review/999").status_code == 404


@pytest.mark.parametrize(
    "path, body, words",
    [
        ("/api/review", {"pgn": "hello"}, "No moves were found"),
        ("/api/read", {"pgn": "1. e4 e5 2. Ke4 Nf6"}, "could not be read past"),
        ("/api/review", {"pgn": FOOLS_MATE, "depth": "endless"}, "depth must be one of"),
        ("/api/move", {"fen": "nonsense", "move": "e4"}, "not a valid FEN"),
        ("/api/move", {"fen": "", "move": "e2e5"}, "not legal"),
        ("/api/move", {"fen": "", "move": "banana"}, "not a move"),
        ("/api/settings", {"engine_path": "/no/such/file"}, "no file"),
        ("/api/settings", {"theme": "pink"}, "Invalid value"),
        ("/api/line", {"fen": "", "moves": ["e4", "e4"]}, "not a move"),
    ],
)
def test_mistakes_get_a_useful_message(client, path, body, words):
    reply = client.post(path, json=body)
    assert reply.status_code == 400
    assert words in reply.json["error"]


def test_without_an_engine_the_page_is_told_so(client, engines):
    engines.ready = False
    assert client.get("/api/state").json["engine"]["ready"] is False
    reply = client.post("/api/review", json={"pgn": FOOLS_MATE})
    assert reply.status_code == 503 and reply.json["engine_missing"] is True


def test_other_websites_are_locked_out(client):
    assert client.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    assert client.get("/api/state", headers={"Host": "127.0.0.1.evil.example"}).status_code == 403
    evil = {"Origin": "https://evil.example"}
    assert client.post("/api/settings", json={}, headers=evil).status_code == 403
    # A form on another site can send text without asking, but not JSON.
    assert client.post("/api/settings", data="{}", content_type="text/plain").status_code == 415
    assert client.get("/api/state", headers={"Host": "localhost:8421"}).status_code == 200


def test_files_outside_the_web_folder_cannot_be_read(client):
    assert client.get("/").status_code == 200
    assert client.get("/web/app.css").status_code == 200
    assert client.get("/web/../server.py").status_code == 404
    assert client.get("/web/%2e%2e/server.py").status_code == 404


def test_scripts_are_sent_as_scripts_whatever_windows_says(client, monkeypatch):
    # Python asks the Windows registry for file types, and some programs change
    # .js there to plain text. Browsers then refuse to run it and the page is blank.
    mimetypes.guess_type("x.js")  # makes sure the list is loaded
    types = dict.fromkeys((".js", ".css", ".svg"), "text/plain")
    monkeypatch.setattr(mimetypes, "_db", mimetypes.MimeTypes())
    mimetypes._db.types_map[True].update(types)
    assert client.get("/web/js/main.js").mimetype == "text/javascript"
    assert client.get("/web/app.css").mimetype == "text/css"
    assert client.get("/web/pieces.svg").mimetype == "image/svg+xml"


def test_a_review_that_has_not_started_stops_at_once(client, engines):
    gate = threading.Event()
    answer = engines.look
    engines.look = lambda boards, depth: gate.wait(5) and answer(boards, depth)
    first, second = (
        client.post("/api/review", json={"pgn": FOOLS_MATE}).json["job"]["id"] for _ in range(2)
    )
    assert client.delete(f"/api/jobs/{second}", json={}).json == {"cancelled": True}
    assert client.get(f"/api/jobs/{second}").json["status"] == "cancelled"
    gate.set()
    assert wait_for(client, first)["status"] == "done"
    assert client.get(f"/api/jobs/{second}").json["status"] == "cancelled"


def test_a_file_that_is_too_big_gets_a_message_a_person_can_use(client):
    reply = client.post("/api/read", json={"pgn": "x" * (33 * 1024 * 1024)})
    assert reply.status_code == 413 and "too large" in reply.json["error"]


def test_skipping_in_practice_needs_no_engine(client, engines):
    game_id = review(client, side="white")
    engines.ready = False
    reply = client.post("/api/practice/skip", json={"game_id": game_id, "ply": 3})
    assert reply.json == {"ok": True}
    assert client.get("/api/practice").json["item"]["ply"] == 3


def test_importing(client):
    games = client.post("/api/import", json={"site": "lichess", "player": "ann"}).json["games"]
    assert games[0]["white"] == "ann"


def test_games_already_reviewed_are_marked(client):
    game_id = review(client)
    other = FOOLS_MATE.replace("Ann", "Someone else")
    listed = client.post("/api/read", json={"pgn": f"{FOOLS_MATE}\n\n{other}"}).json["games"]
    assert [g["saved"] for g in listed] == [game_id, None]


def test_practice_from_one_game(client):
    game_id = review(client, side="white")
    items = client.get(f"/api/practice?game={game_id}").json["items"]
    assert [item["ply"] for item in items] == [3]
    assert client.get("/api/practice?game=999").status_code == 404


def test_all_games_in_one_file(client):
    review(client)
    export = client.get("/api/games/pgn")
    assert "my-reviewed-games.pgn" in export.headers["Content-Disposition"]
    assert export.data.count(b"[White ") == 1


def test_a_game_opened_from_outside_waits_for_the_page(client):
    assert client.post("/api/inbox", json={}).json == {"pgn": None}
    visitors = client.application.extensions["explain_my_move"]["visitors"]
    assert client.post("/api/open", json={"pgn": FOOLS_MATE}).json == {"shown": False}
    assert [name for _, name, _ in visitors.wait(0, 1)] == ["inbox"]
    assert client.post("/api/inbox", json={}).json == {"pgn": FOOLS_MATE}
    assert client.post("/api/inbox", json={}).json == {"pgn": None}
    # Starting the app again without a file only brings it to the front.
    client.application.extensions["explain_my_move"]["show"] = lambda: True
    assert client.post("/api/open", json={"pgn": ""}).json == {"shown": True}
    assert visitors.latest == 1


def test_pages_hear_about_finished_reviews(client):
    stream = client.get("/api/alive")
    lines = iter(stream.response)
    assert next(lines) == b": here\n\n"
    game_id = review(client)
    assert f'"game": {game_id}'.encode() in next(lines)
    stream.close()


def test_a_newer_version_is_mentioned_and_no_internet_is_fine(client, tmp_path):
    assert client.get("/api/update").json["version"] == "99.0.0"

    def offline():
        raise OSError("no internet")

    other = tmp_path / "other"
    other.mkdir()
    app = create_app(other, engines=FakeEngines(), find_update=offline)
    assert app.test_client().get("/api/update").json["checked"] is False


def test_the_app_knows_when_the_last_page_closes():
    visitors = Visitors()
    assert not visitors.any_yet
    with visitors:
        assert visitors.any_yet and visitors.gone_for() == 0
    time.sleep(0.02)
    assert visitors.gone_for() > 0


def test_the_exported_game_keeps_its_clock_times(client):
    timed = """[White "Ann"]
[Black "Bob"]
[TimeControl "60"]
[Result "0-1"]

1. f3 {[%clk 0:00:58]} e5 {[%clk 0:00:59]} 2. g4 {[%clk 0:00:55]} Qh4# {[%clk 0:00:50.5]} 0-1"""
    game_id = review(client, pgn=timed)
    saved = client.get(f"/api/games/{game_id}/pgn").text
    assert saved.count("%clk") == 4
    assert "[%clk 0:00:50.5]" in saved
